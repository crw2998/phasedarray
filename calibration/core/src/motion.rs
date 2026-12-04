//! Motion of the source during one call (the Returns mode's experimental
//! "Motion" view): the direction of the first fraction `f` of the call
//! against that of the last `f`, and from their difference how far and which
//! way the source moved, with an angular rate and its uncertainty.
//!
//! Method, per call (after the calibration's per-call processing, whose
//! validated picks anchor everything):
//!
//! 1. **Segments.** The call template ([`CallSpec::synth`]) is cut into its
//!    first and last `f` (`f` in 0.1..0.5; snapped to the sweep boundary of a
//!    `sweeps` call within 0.005), the cut edge tapered over 1 ms. Each
//!    segment's band is the frequency range the call sweeps in it
//!    ([`CallSpec::inst_band`]; the whole band for noise).
//! 2. **Matched filter** of each channel with each segment template (plain,
//!    not whitened: optimal in white noise), restricted to the segment's band.
//! 3. **Anchored search.** A segment's arrival at channel c is expected at
//!    the full call's validated pick plus the segment's offset in the call,
//!    plus a common offset (the speaker's group delay differs between bands)
//!    plus the change of arrival a direction change Delta-theta would cause.
//!    A steered coherent sum over the valid channels finds the common offset
//!    (envelope over +-0.15..0.4 ms) and Delta-theta (grid +-12 deg, 0.5 deg)
//!    together, so the anchor follows a coherent swing of the source (tens
//!    of deg/s) without letting any single channel move on its own. Each
//!    channel's arrival is then the largest maximum of its band-limited
//!    correlation (gated like the pipeline's reflection gating, but with a
//!    flat-topped gate, which cannot pull the peak) within
//!    +-(12 us + 3 sigma_pick) of that steered position (at most 0.4 carrier
//!    periods of the segment's top frequency): it cannot slip a cycle.
//! 4. **Noise.** Each arrival's sigma is the noise of the correlation's
//!    derivative over the audio before the call (same filter), divided by
//!    the correlation's curvature at the peak: what white or coloured
//!    stationary noise does to that peak, nothing else.
//! 5. **Directions.** Both segments are fitted jointly with a near-field
//!    source: each its own direction and emission time, one shared range
//!    (it cannot change measurably within a call; prior: the full call's
//!    range), with the same channels and the same weights 1 / (sigma_early^2 +
//!    sigma_late^2): then a per-channel model error (array geometry) moves
//!    both directions alike and cancels in their difference. Directions are
//!    parametrised in one tangent plane at the full call's direction (e1 =
//!    increasing azimuth, e2 = increasing elevation), so the difference is
//!    (Delta-az cos el, Delta-el), well defined at the zenith too.
//! 6. **Difference.** d = theta_late - theta_early with covariance
//!    C from the joint fit (sandwich with each segment's own arrival sigmas,
//!    the shared range free with the full call's range as its prior), plus
//!    the range's scale uncertainty (the direction change scales with the
//!    range in the near field; the arrivals pin the range only as well as
//!    the array model allows, so the full call's range sigma is used), plus
//!    the array model's position uncertainty (wrong port positions mis-scale
//!    and rotate the change by ~1-3 % per mm; propagated linearly with the
//!    model's timing sigma x c per axis; zero for a still source). Its
//!    honesty check is the chi^2 of the arrival *differences* after fitting
//!    the direction change (model errors cancel there): C is scaled by
//!    k = max(1, chi^2/dof). Angle = |d| (an angle between two directions is
//!    >= 0: for a still source |d| / sigma is Rayleigh distributed, mean 1.25,
//!    above 2.45 in 5 % of calls); sigma = the 1-sigma of d along d;
//!    significance = angle / sigma; also the Mahalanobis distance and its
//!    p-value (chi^2, 2 dof).
//! 7. **Rate.** Angle / dt, with dt the time between the two segments'
//!    *timing centres*: a matched filter's delay is the average of the
//!    instantaneous delay weighted by the template's squared derivative
//!    (energy x frequency^2), which the end tapers pull inward; nominally
//!    dt = (1 - f) x duration. Both are reported; the rate uses the former
//!    (unbiased, see the simulation in sim/src/motion.rs).
//!
//! **Frequency confound.** A chirp's first and last thirds are different
//! bands (2-4.7 and 7.3-10 kHz for the default). Anything frequency-dependent
//! in the arrival times (diffraction by the towers, the board's reflection a
//! few cm under the ports, the microphones' phase responses) then looks like
//! motion. Calls whose parts have the same spectrum (`sweeps` at f = 1/count,
//! noise) cancel it; [`BiasSample`]s from calls with the source held still
//! measure what remains and are subtracted ([`apply_bias`]).
//!
//! Debugging: `PACAL_MOTION_DEBUG=1` prints each part's steered search and
//! picks and the fit's residuals; `=2` the range and its scale sensitivity.

use crate::direction::{ArrayModel, Ellipse};
use crate::dsp::{band_weight, fft_real, ifft, next_pow2};
use crate::geometry::{angle_between_deg, az_el_of, dist, unit_from_az_el};
use crate::linalg::{inverse_spd, sym_eigen, Mat};
use crate::session::CallOutcome;
use crate::signals::CallSpec;
use pacal_proto::CHANNELS;
use rustfft::{num_complex::Complex64, FftPlanner};
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

pub const MIN_FRACTION: f64 = 0.1;
pub const MAX_FRACTION: f64 = 0.5;
pub const DEFAULT_FRACTION: f64 = 1.0 / 3.0;
/// Stationary-bias samples within this angle of a call's direction are
/// "near" it (used when there are at least `BIAS_MIN_NEAR` of them).
pub const BIAS_NEAR_DEG: f64 = 25.0;
pub const BIAS_MIN_NEAR: usize = 3;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MotionConfig {
    /// Fraction of the call in each segment (0.1..0.5).
    pub fraction: f64,
    /// Direction-change search range and grid, deg.
    pub search_deg: f64,
    pub search_step_deg: f64,
    /// Per-channel window: +-(pick_base_us + pick_k x the full call's arrival sigma).
    pub pick_base_us: f64,
    pub pick_k: f64,
    /// Taper of a segment's cut edge, s.
    pub cut_taper_s: f64,
    /// Upsampling of the correlations for the steered search.
    pub upsample: usize,
    /// Fewest channels for an estimate.
    pub min_channels: usize,
    /// A channel whose residual exceeds max(outlier_min_us, outlier_k x
    /// sqrt(sigma^2 + model sigma^2)) in either segment is dropped from both.
    pub outlier_min_us: f64,
    pub outlier_k: f64,
}

impl Default for MotionConfig {
    fn default() -> Self {
        Self {
            fraction: DEFAULT_FRACTION,
            search_deg: 12.0,
            search_step_deg: 0.5,
            pick_base_us: 12.0,
            pick_k: 3.0,
            cut_taper_s: 0.001,
            upsample: 4,
            min_channels: 5,
            outlier_min_us: 8.0,
            outlier_k: 5.0,
        }
    }
}

/// One segment (early or late part) of the call.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MotionSegment {
    /// Part of the call, ms from its start.
    pub t0_ms: f64,
    pub t1_ms: f64,
    /// Timing centre (squared-derivative-weighted mean time), ms from the call start.
    pub centre_ms: f64,
    /// Frequencies the call covers in this part, Hz.
    pub band_hz: (f64, f64),
    /// RMS frequency of the segment template's spectrum, Hz.
    pub rms_hz: f64,
    pub az_deg: f64,
    pub el_deg: f64,
    /// 1-sigma ellipse from the arrival noise alone (the array model's error,
    /// common to both segments, is not included: it cancels in the difference).
    pub ellipse: Ellipse,
    pub cone68_deg: f64,
    pub cone95_deg: f64,
    /// Median over the used channels of the correlation peak over its noise, dB.
    pub snr_db: f64,
    pub channels: usize,
    /// Arrival per channel relative to the mean over the used ones, us.
    pub arrival_us: [Option<f64>; CHANNELS],
    /// Arrival sigma from noise, us.
    pub sigma_us: [Option<f64>; CHANNELS],
    /// Residual about this segment's fit, us.
    pub resid_us: [Option<f64>; CHANNELS],
    pub rms_us: f64,
}

/// A direction difference (late minus early) with its uncertainty and rates.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MotionDelta {
    /// [Delta-az x cos(el), Delta-el], deg (tangent plane at the call's direction).
    pub d_deg: [f64; 2],
    /// Covariance of `d_deg` (after the chi^2 scaling and any bias), deg^2.
    pub cov_deg2: [[f64; 2]; 2],
    /// |d|, deg, and its 1-sigma along d.
    pub angle_deg: f64,
    pub sigma_deg: f64,
    /// The same sigma from the arrival noise alone (no chi^2 scaling, no bias uncertainty).
    pub sigma_noise_deg: f64,
    /// angle / sigma.
    pub significance: f64,
    /// sqrt(d' C^-1 d) and its p-value for a still source (chi^2, 2 dof).
    pub mahalanobis: f64,
    pub p_value: f64,
    /// Angular rate and its 1-sigma, deg/s; its components along increasing
    /// azimuth (x cos el) and elevation.
    pub rate_deg_s: f64,
    pub rate_sigma_deg_s: f64,
    pub rate_az_deg_s: f64,
    pub rate_el_deg_s: f64,
    pub rate_az_sigma_deg_s: f64,
    pub rate_el_sigma_deg_s: f64,
    /// Direction of travel on the sky plot (seen from above, +Y up),
    /// clockwise from +Y (rear), deg; and its 1-sigma (180 when undetermined).
    pub bearing_deg: f64,
    pub bearing_sigma_deg: f64,
}

/// The stationary bias subtracted from an estimate.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MotionBias {
    /// Mean early -> late difference of the still calls used, deg.
    pub d_deg: [f64; 2],
    /// Its uncertainty (covariance of the mean), deg^2.
    pub cov_deg2: [[f64; 2]; 2],
    /// Scatter (std) of the still calls about their mean, deg per axis.
    pub scatter_deg: [f64; 2],
    pub n: usize,
    /// All samples were within `BIAS_NEAR_DEG` of this call's direction
    /// (else: all still calls of this call type and fraction were used).
    pub near: bool,
    /// |mean|, deg.
    pub angle_deg: f64,
}

/// One still call's raw difference (stored by the server per call type and fraction).
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct BiasSample {
    pub az_deg: f64,
    pub el_deg: f64,
    pub d_deg: [f64; 2],
    pub cov_deg2: [[f64; 2]; 2],
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MotionEstimate {
    pub call: String,
    pub duration_ms: f64,
    /// Fraction of the call in each segment (after snapping).
    pub fraction: f64,
    pub segments: [MotionSegment; 2],
    /// Time between the segments' timing centres, and the nominal (1 - f) x duration, ms.
    pub dt_ms: f64,
    pub dt_nominal_ms: f64,
    /// Both segments have the same spectrum (sweeps at a sweep boundary, noise).
    pub same_spectrum: bool,
    pub note: Option<String>,
    /// Full call's direction and the fixed range of both fits.
    pub az_deg: f64,
    pub el_deg: f64,
    pub range_mm: f64,
    /// chi^2 / dof of the arrival differences after the direction change, and dof.
    pub chi2_dof: f64,
    pub dof: usize,
    pub channels_used: [bool; CHANNELS],
    /// Before any bias correction.
    pub raw: MotionDelta,
    /// After the stationary-bias correction (equal to `raw` without one).
    pub delta: MotionDelta,
    pub bias: Option<MotionBias>,
    /// This estimate as a stationary-bias sample.
    pub sample: BiasSample,
    pub compute_ms: f64,
}

// ------------------------------------------------------------ helpers

/// Band-limited correlation y(lag) = Re sum_k g[k] e^{j 2 pi (k0 + k) lag / n}
/// and its first two derivatives (lag in samples).
struct Corr {
    k0: usize,
    n: usize,
    g: Vec<Complex64>,
}

impl Corr {
    fn eval(&self, lag: f64) -> (f64, f64, f64) {
        let dw = 2.0 * PI / self.n as f64;
        let ph0 = dw * self.k0 as f64 * lag;
        let mut e = Complex64::new(ph0.cos(), ph0.sin());
        let rot = Complex64::new((dw * lag).cos(), (dw * lag).sin());
        let (mut r, mut d1, mut d2) = (0.0, 0.0, 0.0);
        for (i, c) in self.g.iter().enumerate() {
            let w = dw * (self.k0 + i) as f64;
            let v = c * e;
            r += v.re;
            d1 -= w * v.im;
            d2 -= w * w * v.re;
            e *= rot;
        }
        (r, d1, d2)
    }
}

/// Analytic signal on a fine grid (lag L in samples -> index L * up - j_lo).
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
}

fn tangent_basis(u: [f64; 3]) -> ([f64; 3], [f64; 3]) {
    let (az, el) = az_el_of(u);
    let (a, e) = (az.to_radians(), el.to_radians());
    ([-a.sin(), a.cos(), 0.0], [-e.sin() * a.cos(), -e.sin() * a.sin(), e.cos()])
}

fn unit_at(u0: [f64; 3], e1: [f64; 3], e2: [f64; 3], th: [f64; 2]) -> [f64; 3] {
    let v = [u0[0] + th[0] * e1[0] + th[1] * e2[0], u0[1] + th[0] * e1[1] + th[1] * e2[1], u0[2] + th[0] * e1[2] + th[1] * e2[2]];
    let n = dist(v, [0.0; 3]);
    [v[0] / n, v[1] / n, v[2] / n]
}

/// The fraction actually used: clamped to 0.1..0.5, and for a `sweeps`
/// call snapped to a sweep boundary when within 0.005 of one.
pub fn effective_fraction(call: &CallSpec, f: f64) -> f64 {
    let f = if f.is_finite() { f.clamp(MIN_FRACTION, MAX_FRACTION) } else { DEFAULT_FRACTION };
    if let CallSpec::Sweeps { count, .. } = call {
        let k = (f * *count as f64).round();
        if k >= 1.0 && (f - k / *count as f64).abs() < 0.005 {
            return k / *count as f64;
        }
    }
    f
}

/// Whether the two segments at fraction `f` have the same spectrum, and a
/// note for the phone when they do not (or only statistically).
pub fn spectrum_note(call: &CallSpec, f: f64) -> (bool, Option<String>) {
    match call {
        CallSpec::Sweeps { count, .. } => {
            let k = f * *count as f64;
            if (k - k.round()).abs() < 1e-6 {
                (true, None)
            } else {
                (false, Some(format!("f = {:.0} % does not fall on a sweep boundary (every {:.1} %): the two parts are different pieces of the sweeps, so they differ in frequency and frequency-dependent effects can look like motion", 100.0 * f, 100.0 / *count as f64)))
            }
        }
        CallSpec::Noise { .. } => (true, if f < 0.15 { Some("short noise segments: the 64 tones are not resolved, so the two parts' spectra differ somewhat".into()) } else { None }),
        _ => (false, Some("the two parts of this call cover different frequencies: frequency-dependent effects (diffraction, a reflector under the ports, microphone phase) look like motion. Use the stationary-bias calibration, or a call whose parts have the same spectrum (Motion sweeps, noise)".into())),
    }
}

/// Timing centre of a segment template (s, from its first sample):
/// mean time weighted by the squared band-limited derivative.
fn timing_centre(planner: &mut FftPlanner<f64>, seg: &[f64], fs: f64, band: (f64, f64)) -> (f64, f64) {
    let n = next_pow2(seg.len() * 2 + 64);
    let s = fft_real(planner, seg, n);
    let df = fs / n as f64;
    let mut d = vec![Complex64::new(0.0, 0.0); n];
    let (mut p2, mut pf2) = (0.0, 0.0);
    for k in 1..n / 2 {
        let f = k as f64 * df;
        let w = band_weight(f, band.0, band.1, 400.0);
        if w > 0.0 {
            // Analytic derivative (positive frequencies, doubled).
            d[k] = s[k] * Complex64::new(0.0, 2.0 * PI * f) * (2.0 * w);
            p2 += w * s[k].norm_sqr();
            pf2 += w * s[k].norm_sqr() * f * f;
        }
    }
    let y = ifft(planner, d);
    let (mut sw, mut swt) = (0.0, 0.0);
    for (i, v) in y.iter().enumerate().take(seg.len() + 32) {
        let q = v.re * v.re;
        sw += q;
        swt += q * i as f64;
    }
    (swt / sw.max(1e-300) / fs, (pf2 / p2.max(1e-300)).sqrt())
}

fn deg2(c: &[[f64; 2]; 2]) -> [[f64; 2]; 2] {
    let k = (180.0 / PI).powi(2);
    [[c[0][0] * k, c[0][1] * k], [c[1][0] * k, c[1][1] * k]]
}

/// Ellipse (1-sigma, deg) of a 2x2 covariance in deg^2, as in [`crate::direction`].
fn ellipse_of(c: &[[f64; 2]; 2]) -> Ellipse {
    let mut m = Mat::zeros(2, 2);
    for i in 0..2 {
        for j in 0..2 {
            m[(i, j)] = c[i][j];
        }
    }
    let (ev, evec) = sym_eigen(&m);
    Ellipse { major_deg: ev[1].max(0.0).sqrt(), minor_deg: ev[0].max(0.0).sqrt(), angle_deg: evec[(1, 1)].atan2(evec[(0, 1)]).to_degrees() }
}

/// Numbers of a difference `d` (deg, tangent plane at az/el) with covariance
/// `cov` (deg^2); `noise_cov`: the noise-only covariance; `dt_s`: lever arm.
pub fn delta_of(d: [f64; 2], cov: [[f64; 2]; 2], noise_cov: [[f64; 2]; 2], dt_s: f64, az_deg: f64, el_deg: f64) -> MotionDelta {
    let angle = d[0].hypot(d[1]);
    let along = |c: &[[f64; 2]; 2]| -> f64 {
        if angle > 1e-12 {
            let u = [d[0] / angle, d[1] / angle];
            (u[0] * u[0] * c[0][0] + 2.0 * u[0] * u[1] * c[0][1] + u[1] * u[1] * c[1][1]).max(0.0).sqrt()
        } else {
            (0.5 * (c[0][0] + c[1][1])).max(0.0).sqrt()
        }
    };
    let sigma = along(&cov);
    let perp = if angle > 1e-12 {
        let v = [-d[1] / angle, d[0] / angle];
        (v[0] * v[0] * cov[0][0] + 2.0 * v[0] * v[1] * cov[0][1] + v[1] * v[1] * cov[1][1]).max(0.0).sqrt()
    } else {
        sigma
    };
    let det = cov[0][0] * cov[1][1] - cov[0][1] * cov[1][0];
    let maha = if det > 1e-30 { ((cov[1][1] * d[0] * d[0] - 2.0 * cov[0][1] * d[0] * d[1] + cov[0][0] * d[1] * d[1]) / det).max(0.0).sqrt() } else { 0.0 };
    // Sky-plot displacement (azimuthal equidistant, r = (90 - el) / 90, +Y up)
    // of a tangent-plane step (d1 along increasing azimuth, d2 along elevation).
    let (a, e) = (az_deg.to_radians(), el_deg.to_radians());
    let eps = PI / 2.0 - e;
    let k = if eps.sin().abs() > 1e-9 { eps / eps.sin() } else { 1.0 };
    let dx = -d[1] * a.cos() - k * d[0] * a.sin();
    let dy = -d[1] * a.sin() + k * d[0] * a.cos();
    let bearing = dx.atan2(dy).to_degrees().rem_euclid(360.0);
    let dt = dt_s.max(1e-6);
    MotionDelta {
        d_deg: d,
        cov_deg2: cov,
        angle_deg: angle,
        sigma_deg: sigma,
        sigma_noise_deg: along(&noise_cov),
        significance: if sigma > 0.0 { angle / sigma } else { 0.0 },
        mahalanobis: maha,
        p_value: (-0.5 * maha * maha).exp(),
        rate_deg_s: angle / dt,
        rate_sigma_deg_s: sigma / dt,
        rate_az_deg_s: d[0] / dt,
        rate_el_deg_s: d[1] / dt,
        rate_az_sigma_deg_s: cov[0][0].max(0.0).sqrt() / dt,
        rate_el_sigma_deg_s: cov[1][1].max(0.0).sqrt() / dt,
        bearing_deg: bearing,
        bearing_sigma_deg: if angle > perp { (perp / angle).atan().to_degrees() } else { 180.0 },
    }
}

/// The stationary bias for a call at (az, el) from still calls of the same
/// call type and fraction: the mean of those within `BIAS_NEAR_DEG` if there
/// are at least `BIAS_MIN_NEAR`, else of all. `None` without samples.
pub fn bias_from(samples: &[BiasSample], az_deg: f64, el_deg: f64) -> Option<MotionBias> {
    if samples.is_empty() {
        return None;
    }
    let u = unit_from_az_el(az_deg, el_deg);
    let near: Vec<&BiasSample> = samples.iter().filter(|s| angle_between_deg(unit_from_az_el(s.az_deg, s.el_deg), u) <= BIAS_NEAR_DEG).collect();
    let (use_near, set): (bool, Vec<&BiasSample>) = if near.len() >= BIAS_MIN_NEAR { (true, near) } else { (false, samples.iter().collect()) };
    let n = set.len() as f64;
    let mean = [set.iter().map(|s| s.d_deg[0]).sum::<f64>() / n, set.iter().map(|s| s.d_deg[1]).sum::<f64>() / n];
    // Covariance of the mean: the samples' own scatter when there are enough
    // of them (it includes whatever varies from call to call), never less
    // than their stated noise.
    let mut scat = [[0.0; 2]; 2];
    let mut stated = [[0.0; 2]; 2];
    for s in &set {
        let r = [s.d_deg[0] - mean[0], s.d_deg[1] - mean[1]];
        for i in 0..2 {
            for j in 0..2 {
                scat[i][j] += r[i] * r[j] / (n - 1.0).max(1.0);
                stated[i][j] += s.cov_deg2[i][j] / n;
            }
        }
    }
    let use_scatter = set.len() >= 3;
    let mut cov = [[0.0; 2]; 2];
    for i in 0..2 {
        for j in 0..2 {
            let sc = if use_scatter { scat[i][j] } else { 0.0 };
            cov[i][j] = sc.max(stated[i][j]) / n;
            if i != j {
                cov[i][j] = if use_scatter { scat[i][j] / n } else { stated[i][j] / n };
            }
        }
    }
    Some(MotionBias {
        d_deg: mean,
        cov_deg2: cov,
        scatter_deg: [scat[0][0].max(0.0).sqrt(), scat[1][1].max(0.0).sqrt()],
        n: set.len(),
        near: use_near,
        angle_deg: mean[0].hypot(mean[1]),
    })
}

/// Subtract a stationary bias from an estimate (`delta` from `raw`; the
/// bias's own uncertainty is added to the covariance).
pub fn apply_bias(est: &mut MotionEstimate, bias: Option<MotionBias>) {
    let r = &est.raw;
    est.delta = match &bias {
        Some(b) => {
            let d = [r.d_deg[0] - b.d_deg[0], r.d_deg[1] - b.d_deg[1]];
            let mut cov = r.cov_deg2;
            for i in 0..2 {
                for j in 0..2 {
                    cov[i][j] += b.cov_deg2[i][j];
                }
            }
            let noise = noise_cov_of(r);
            delta_of(d, cov, noise, est.dt_ms * 1e-3, est.az_deg, est.el_deg)
        }
        None => r.clone(),
    };
    est.bias = bias;
}

/// The noise-only covariance of a raw delta (its covariance without the chi^2 scaling).
fn noise_cov_of(r: &MotionDelta) -> [[f64; 2]; 2] {
    let s = if r.sigma_deg > 0.0 { (r.sigma_noise_deg / r.sigma_deg).powi(2) } else { 1.0 };
    [[r.cov_deg2[0][0] * s, r.cov_deg2[0][1] * s], [r.cov_deg2[1][0] * s, r.cov_deg2[1][1] * s]]
}

// ------------------------------------------------------------ estimate

/// Per segment and channel: arrival (sub-window samples), sigma (us), SNR (linear).
struct SegPicks {
    tau: [Option<f64>; CHANNELS],
    sigma_us: [f64; CHANNELS],
    snr: [f64; CHANNELS],
    /// Steered-search direction change (tangent plane, rad).
    theta: [f64; 2],
}

/// The motion estimate of one call. `chans`/`first_frame`/`fs`: the search
/// window as given to [`crate::session::process_call`]; `outcome`: its
/// result (validated picks, direction). Errors say why there is none.
#[allow(clippy::too_many_arguments)]
pub fn estimate(planner: &mut FftPlanner<f64>, chans: &[Vec<f64>], first_frame: f64, fs: f64, call: &CallSpec, model: &ArrayModel, outcome: &CallOutcome, cfg: &MotionConfig) -> Result<MotionEstimate, String> {
    let t_start = std::time::Instant::now();
    let arr = outcome.arrivals.as_ref().ok_or("no validated picks to anchor on (the call has no arrivals)")?;
    let dir = outcome.direction.as_ref().ok_or("no direction for this call")?;
    let valid = arr.valid;
    if valid.iter().filter(|&&v| v).count() < cfg.min_channels {
        return Err("too few valid channels".into());
    }
    let f = effective_fraction(call, cfg.fraction);
    let (same_spectrum, note) = spectrum_note(call, f);
    let dur = call.duration();
    let template = call.synth(fs);
    let tlen = template.len();
    let seg_len = (f * dur * fs).round() as usize;
    if seg_len < 16 {
        return Err("segments too short".into());
    }
    let late_off = ((1.0 - f) * dur * fs).round() as usize;
    let cut = ((cfg.cut_taper_s * fs).round() as usize).min(seg_len / 5).max(1);
    let mut early: Vec<f64> = template[..(seg_len + 1).min(tlen)].to_vec();
    let mut late: Vec<f64> = template[late_off..].to_vec();
    let ne = early.len();
    for i in 0..cut {
        let w = 0.5 - 0.5 * (PI * i as f64 / cut as f64).cos();
        early[ne - 1 - i] *= w;
        late[i] *= w;
    }
    let segs = [(early, 0usize), (late, late_off)];
    let (lo_b, hi_b) = call.band();
    let seg_band = |off: usize, len: usize| -> (f64, f64) {
        let (a, b) = call.inst_band(off as f64 / fs, ((off + len) as f64 / fs).min(dur));
        (a.max(lo_b), b.min(hi_b))
    };

    // Sub-window: audio before the call for the noise, the call, 20 ms after.
    let wlen = chans[0].len();
    let s_call = outcome.start_frame - first_frame;
    let pre = ((seg_len as f64 / fs + 0.05).max(0.07) * fs).ceil();
    let lo = (s_call - pre).floor().max(0.0) as usize;
    let hi = ((s_call + tlen as f64 + 0.02 * fs).ceil() as usize).min(wlen);
    if hi <= lo + tlen + 64 {
        return Err("call too close to the edge of the audio".into());
    }
    let len = hi - lo;
    let s0 = s_call - lo as f64;
    let n = next_pow2(len + tlen + 64);
    let edge = (0.002 * fs) as usize;
    let specs: Vec<Option<Vec<Complex64>>> = (0..CHANNELS)
        .map(|c| {
            valid[c].then(|| {
                let x = &chans[c][lo..hi];
                let mean = x.iter().sum::<f64>() / len as f64;
                let xs: Vec<f64> = x
                    .iter()
                    .enumerate()
                    .map(|(i, v)| {
                        let d = i.min(len - 1 - i);
                        let w = if d < edge { 0.5 - 0.5 * (PI * d as f64 / edge as f64).cos() } else { 1.0 };
                        (v - mean) * w
                    })
                    .collect();
                fft_real(planner, &xs, n)
            })
        })
        .collect();

    // Geometry of the steered search: near-field source at the call's range.
    let cen = model.centroid();
    let u0 = unit_from_az_el(dir.az_deg, dir.el_deg);
    let (e1, e2) = tangent_basis(u0);
    let range = dir.range_mm.clamp(200.0, 20_000.0);
    let c_mm = model.c_mm_per_us;
    let p_us = |u: [f64; 3], ch: usize| -> f64 {
        let s = [cen[0] + range * u[0], cen[1] + range * u[1], cen[2] + range * u[2]];
        dist(s, model.pos_mm[ch]) / c_mm + model.delay_us[ch]
    };
    let p0: [f64; CHANNELS] = std::array::from_fn(|ch| p_us(u0, ch));
    // The full call's picks about its own direction fit (emission time = weighted mean).
    let pick_resid: [f64; CHANNELS] = {
        let w: Vec<f64> = (0..CHANNELS).map(|ch| if valid[ch] { 1.0 / (arr.sigma_us[ch].max(0.2).powi(2) + model.model_sigma_us.powi(2)) } else { 0.0 }).collect();
        let sw: f64 = w.iter().sum();
        let t: f64 = (0..CHANNELS).map(|ch| w[ch] * (arr.a_us[ch] - p0[ch])).sum::<f64>() / sw.max(1e-300);
        std::array::from_fn(|ch| if valid[ch] { arr.a_us[ch] - p0[ch] - t } else { 0.0 })
    };
    let to_s = 1e-6 * fs;
    let df = fs / n as f64;

    let mut picks: Vec<SegPicks> = Vec::new();
    let mut seg_info = Vec::new();
    for (seg, off) in &segs {
        let band = seg_band(*off, seg.len());
        let bw = (band.1 - band.0).max(300.0);
        let (centre_s, rms_hz) = timing_centre(planner, seg, fs, band);
        seg_info.push((band, *off as f64 / fs + centre_s, rms_hz, *off as f64 / fs, (*off + seg.len()) as f64 / fs));
        let tspec = fft_real(planner, seg, n);
        let k_lo = ((band.0 - 400.0).max(100.0) / df).ceil() as usize;
        let k_hi = (((band.1 + 400.0).min(0.5 * fs - 100.0)) / df).floor() as usize;
        // Anchors (sub-window samples): the validated pick + the segment's offset.
        let anchor: [f64; CHANNELS] = std::array::from_fn(|ch| s0 + arr.a_us[ch] * to_s + *off as f64);
        let up = cfg.upsample.max(1);
        let span = (cfg.search_deg.to_radians() * 400.0 + 600.0) * to_s + 0.0015 * fs;
        let amin = (0..CHANNELS).filter(|&ch| valid[ch]).map(|ch| anchor[ch]).fold(f64::INFINITY, f64::min);
        let amax = (0..CHANNELS).filter(|&ch| valid[ch]).map(|ch| anchor[ch]).fold(f64::NEG_INFINITY, f64::max);
        let j_lo = ((amin - span) * up as f64).floor() as i64;
        let j_hi = ((amax + span) * up as f64).ceil() as i64;
        let mut fine: Vec<Option<Fine>> = Vec::new();
        let mut corr: Vec<Option<Vec<Complex64>>> = Vec::new();
        let mut noise: [(f64, f64); CHANNELS] = [(0.0, 0.0); CHANNELS];
        // Noise-only lags: the segment template ends 2 ms before the call (or,
        // if the window starts too late, after the call and its first 30 ms of reverberation).
        let nl0 = 2 * edge + 8;
        let nl1 = (s0 - seg.len() as f64 - 0.002 * fs).floor() as isize;
        let noise_lags: Vec<usize> = if nl1 - nl0 as isize >= 100 {
            (nl0..nl1 as usize).collect()
        } else {
            let a = (s0 + tlen as f64 + 0.03 * fs).ceil() as usize;
            let b = len.saturating_sub(seg.len() + 2 * edge);
            if b > a + 100 {
                (a..b).collect()
            } else {
                return Err("not enough audio around the call to measure the noise".into());
            }
        };
        for ch in 0..CHANNELS {
            let Some(xs) = &specs[ch] else {
                fine.push(None);
                corr.push(None);
                continue;
            };
            let g: Vec<Complex64> = (k_lo..=k_hi).map(|k| xs[k] * tspec[k].conj() * band_weight(k as f64 * df, band.0, band.1, 400.0)).collect();
            // Fine analytic correlation for the steered search.
            let big = n * up;
            let mut buf = vec![Complex64::new(0.0, 0.0); big];
            for (i, v) in g.iter().enumerate() {
                buf[k_lo + i] = v * 2.0;
            }
            planner.plan_fft_inverse(big).process(&mut buf);
            let jl = j_lo.max(0) as usize;
            let jh = (j_hi.max(0) as usize).min(big);
            let v: Vec<Complex64> = (jl..jh).map(|j| buf[j]).collect();
            // Value (Re) and derivative noise on the original grid.
            let mut dbuf = vec![Complex64::new(0.0, 0.0); n];
            for (i, v) in g.iter().enumerate() {
                let w = 2.0 * PI * (k_lo + i) as f64 / n as f64;
                dbuf[k_lo + i] = v * Complex64::new(0.0, 2.0 * w);
            }
            planner.plan_fft_inverse(n).process(&mut dbuf);
            let (mut s1, mut s2) = (0.0, 0.0);
            for &l in &noise_lags {
                s1 += buf[l * up].re.powi(2);
                s2 += dbuf[l].re.powi(2);
            }
            // Both IFFTs hold twice the correlation (analytic, positive frequencies doubled).
            let m = noise_lags.len() as f64;
            noise[ch] = (0.5 * (s1 / m).sqrt(), 0.5 * (s2 / m).sqrt());
            fine.push(Some(Fine { up: up as f64, j_lo: jl as i64, v }));
            corr.push(Some(g));
        }
        let used: Vec<usize> = (0..CHANNELS).filter(|&ch| fine[ch].is_some()).collect();
        let coherent = |th: [f64; 2], delta: f64| -> Complex64 {
            let u = unit_at(u0, e1, e2, th);
            used.iter().map(|&ch| fine[ch].as_ref().unwrap().at(anchor[ch] + (p_us(u, ch) - p0[ch]) * to_s + delta)).sum()
        };
        // 1. Common offset: envelope of the coherent sum without a direction change.
        let common_us = (1.5e6 / bw).clamp(150.0, 400.0);
        let step = 10.0 * to_s;
        let nd = (common_us * to_s / step).ceil() as i64;
        let mut best = (f64::NEG_INFINITY, 0.0);
        for i in -nd..=nd {
            let v = coherent([0.0, 0.0], i as f64 * step).norm();
            if v > best.0 {
                best = (v, i as f64 * step);
            }
        }
        let d_env = best.1;
        // 2. Direction change and offset together (offset within +-100 us of the envelope's).
        let ng = (cfg.search_deg / cfg.search_step_deg).round() as i64;
        let sr = cfg.search_step_deg.to_radians();
        let mut best = (f64::NEG_INFINITY, [0.0, 0.0], d_env);
        for a in -ng..=ng {
            for b in -ng..=ng {
                if (a * a + b * b) as f64 > (ng * ng) as f64 + 0.5 {
                    continue;
                }
                let th = [a as f64 * sr, b as f64 * sr];
                let u = unit_at(u0, e1, e2, th);
                let shift: Vec<f64> = used.iter().map(|&ch| anchor[ch] + (p_us(u, ch) - p0[ch]) * to_s).collect();
                for i in -10..=10 {
                    let d = d_env + i as f64 * step;
                    let v: Complex64 = used.iter().zip(&shift).map(|(&ch, s)| fine[ch].as_ref().unwrap().at(s + d)).sum();
                    let v = v.norm();
                    if v > best.0 {
                        best = (v, th, d);
                    }
                }
            }
        }
        let (_, theta, d2) = best;
        // 3. Carrier fringe of the common offset nearest that envelope peak.
        let fc = 0.5 * (band.0 + band.1);
        let half = 0.6 / fc * fs;
        let mut bestd = (f64::NEG_INFINITY, d2);
        let m = (half / (1.0 * to_s)).ceil() as i64;
        for i in -m..=m {
            let d = d2 + i as f64 * to_s;
            let v = coherent(theta, d).re;
            if v > bestd.0 {
                bestd = (v, d);
            }
        }
        let delta = bestd.1;
        // 4. Each channel's own peak near the steered position (gated correlation).
        let u = unit_at(u0, e1, e2, theta);
        let gate_half = (1.6e6 / bw).clamp(150.0, 1000.0) * to_s;
        let max_win = 0.4 / band.1 * 1e6;
        // One channel's arrival: the largest interior maximum of its gated
        // correlation within the window around `centre` (sub-window samples),
        // refined by Newton: (lag, sigma us, SNR).
        let seg_pick = |planner: &mut FftPlanner<f64>, corr: &[Option<Vec<Complex64>>], ch: usize, centre: f64| -> Option<(f64, f64, f64)> {
            let g = corr[ch].as_ref().unwrap();
            // Gate the analytic correlation around `centre`: flat over
            // +-gate_half / 2, cosine tapers to +-gate_half. (A Hann gate's
            // curvature would pull the peak toward the gate centre by ~10 %
            // of their offset at 6 kHz, and the steered centre is a few us off.)
            let mut z = vec![Complex64::new(0.0, 0.0); n];
            for (i, v) in g.iter().enumerate() {
                z[k_lo + i] = v * 2.0;
            }
            let mut z = ifft(planner, z);
            for (t, v) in z.iter_mut().enumerate() {
                let x = ((t as f64 - centre) / gate_half).abs();
                *v *= if x <= 0.5 {
                    1.0
                } else if x < 1.0 {
                    0.5 + 0.5 * (PI * (x - 0.5) / 0.5).cos()
                } else {
                    0.0
                };
            }
            planner.plan_fft_forward(n).process(&mut z);
            // The gate widens the spectrum by ~1 / gate: keep 1.5 kHz either side.
            let g_lo = ((band.0 - 1500.0).max(df) / df).floor() as usize;
            let g_hi = (((band.1 + 1500.0).min(0.5 * fs - df)) / df).ceil() as usize;
            let cg = Corr { k0: g_lo, n, g: z[g_lo..=g_hi].iter().map(|v| v * 0.5).collect() };
            let win_us = (cfg.pick_base_us + cfg.pick_k * arr.sigma_us[ch].max(0.3)).min(max_win);
            let w = win_us * to_s;
            let steps = (2.0 * win_us).ceil() as usize;
            let vals: Vec<f64> = (0..=steps).map(|i| cg.eval(centre - w + 2.0 * w * i as f64 / steps as f64).0).collect();
            let bi = (1..steps).filter(|&i| vals[i] >= vals[i - 1] && vals[i] >= vals[i + 1]).max_by(|&a, &b| vals[a].partial_cmp(&vals[b]).unwrap())?;
            let h = 2.0 * w / steps as f64;
            let mut lag = centre - w + bi as f64 * h;
            let mut d2v = -1.0;
            for _ in 0..10 {
                let (_, d1, dd) = cg.eval(lag);
                d2v = dd;
                if dd >= 0.0 {
                    break;
                }
                let st = (-d1 / dd).clamp(-h, h);
                lag = (lag + st).clamp(centre - w, centre + w);
                if st.abs() < 1e-7 {
                    break;
                }
            }
            let (yv, _, dd) = cg.eval(lag);
            // A maximum pinned to the window's edge is not this window's.
            if dd >= 0.0 || d2v >= 0.0 || yv <= 0.0 || (lag - centre).abs() > w - 1e-6 {
                return None;
            }
            // Noise: derivative noise / curvature (both per sample) -> us; SNR.
            Some((lag, (noise[ch].1 / dd.abs()) / to_s, yv / noise[ch].0.max(1e-300)))
        };
        let mut sp = SegPicks { tau: [None; CHANNELS], sigma_us: [0.0; CHANNELS], snr: [0.0; CHANNELS], theta };
        for &ch in &used {
            if let Some(pk) = seg_pick(planner, &corr, ch, anchor[ch] + (p_us(u, ch) - p0[ch]) * to_s + delta) {
                (sp.tau[ch], sp.sigma_us[ch], sp.snr[ch]) = (Some(pk.0), pk.1, pk.2);
            } else if pick_resid[ch].abs() > 2.0 {
                // A fast swing smears the full call: its pick for this channel
                // may be off. Try the model's prediction for the steered direction.
                if let Some(pk) = seg_pick(planner, &corr, ch, anchor[ch] - pick_resid[ch] * to_s + (p_us(u, ch) - p0[ch]) * to_s + delta) {
                    (sp.tau[ch], sp.sigma_us[ch], sp.snr[ch]) = (Some(pk.0), pk.1, pk.2);
                }
            }
        }
        if std::env::var("PACAL_MOTION_DEBUG").is_ok_and(|v| v == "1") {
            eprintln!("motion seg off {off}: theta {:.2},{:.2} deg delta {:.1} us; picks {:?}; pick resid {:?}", theta[0].to_degrees(), theta[1].to_degrees(), delta / to_s,
                (0..CHANNELS).map(|ch| sp.tau[ch].map(|t| ((t - anchor[ch] - (p_us(u, ch) - p0[ch]) * to_s - delta) / to_s * 10.0).round() / 10.0)).collect::<Vec<_>>(), pick_resid.map(|r| (r * 10.0).round() / 10.0));
        }
        picks.push(sp);
    }


    // Joint fit of both segments: each its own direction (tangent plane at
    // the call's direction) and emission offset, one shared range (it cannot
    // change measurably within a call; its prior is the full call's range
    // estimate), the same channels and the same weights.
    let mut use_ch: [bool; CHANNELS] = std::array::from_fn(|ch| valid[ch] && picks[0].tau[ch].is_some() && picks[1].tau[ch].is_some() && picks[0].sigma_us[ch].is_finite() && picks[1].sigma_us[ch].is_finite());
    // Arrivals in us on a per-segment base (segment offset removed).
    let a_us: Vec<[f64; CHANNELS]> = (0..2).map(|s| std::array::from_fn(|ch| picks[s].tau[ch].map_or(0.0, |t| (t - segs[s].1 as f64) / to_s))).collect();
    let ln_r0 = range.ln();
    let sd_ln_r = if dir.range_lo_mm > 0.0 && dir.range_hi_mm > dir.range_lo_mm { (0.5 * (dir.range_hi_mm / dir.range_lo_mm).ln()).clamp(0.1, 1.5) } else { 1.0 };
    type Pos = [[f64; 3]; CHANNELS];
    let p_r = |pos: &Pos, th: [f64; 2], ln_r: f64, ch: usize| -> f64 {
        let u = unit_at(u0, e1, e2, th);
        let r = ln_r.exp();
        let s = [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]];
        dist(s, pos[ch]) / c_mm + model.delay_us[ch]
    };
    // Parameters: [theta_early (2), theta_late (2), t_early, t_late, ln R].
    const NP: usize = 7;
    let row = |pos: &Pos, x: &[f64; NP], s: usize, ch: usize| -> (f64, [f64; NP]) {
        let th = [x[2 * s], x[2 * s + 1]];
        let p0 = p_r(pos, th, x[6], ch);
        let mut j = [0.0; NP];
        let h = 1e-6;
        j[2 * s] = (p_r(pos, [th[0] + h, th[1]], x[6], ch) - p_r(pos, [th[0] - h, th[1]], x[6], ch)) / (2.0 * h);
        j[2 * s + 1] = (p_r(pos, [th[0], th[1] + h], x[6], ch) - p_r(pos, [th[0], th[1] - h], x[6], ch)) / (2.0 * h);
        j[4 + s] = 1.0;
        j[6] = (p_r(pos, th, x[6] + 1e-5, ch) - p_r(pos, th, x[6] - 1e-5, ch)) / 2e-5;
        (a_us[s][ch] - x[4 + s] - p0, j)
    };
    let pos0: Pos = model.pos_mm;
    let weights = |used: &[bool; CHANNELS]| -> [f64; CHANNELS] { std::array::from_fn(|ch| if used[ch] { 1.0 / (picks[0].sigma_us[ch].powi(2) + picks[1].sigma_us[ch].powi(2)).max(1e-6) } else { 0.0 }) };
    let normal = |pos: &Pos, x: &[f64; NP], w: &[f64; CHANNELS], used: &[bool; CHANNELS], prior: (f64, f64)| -> (Mat, [f64; NP]) {
        let mut h = Mat::zeros(NP, NP);
        let mut g = [0.0; NP];
        for s in 0..2 {
            for ch in 0..CHANNELS {
                if !used[ch] {
                    continue;
                }
                let (r, j) = row(pos, x, s, ch);
                for p in 0..NP {
                    g[p] += w[ch] * j[p] * r;
                    for q in 0..NP {
                        h[(p, q)] += w[ch] * j[p] * j[q];
                    }
                }
            }
        }
        h[(6, 6)] += 1.0 / (prior.1 * prior.1);
        g[6] -= (x[6] - prior.0) / (prior.1 * prior.1);
        (h, g)
    };
    let fit = |pos: &Pos, w: &[f64; CHANNELS], used: &[bool; CHANNELS], prior: (f64, f64), init: Option<[f64; NP]>| -> [f64; NP] {
        let mut x = init.unwrap_or([picks[0].theta[0], picks[0].theta[1], picks[1].theta[0], picks[1].theta[1], 0.0, 0.0, prior.0]);
        x[6] = if init.is_some() { x[6] } else { prior.0 };
        // Emission offsets first (linear), then Gauss-Newton on all.
        for s in 0..2 {
            let (mut sw, mut swr) = (0.0, 0.0);
            for ch in 0..CHANNELS {
                if used[ch] {
                    sw += w[ch];
                    swr += w[ch] * row(pos, &x, s, ch).0;
                }
            }
            x[4 + s] += swr / sw.max(1e-300);
        }
        // Levenberg-Marquardt: a step is kept only if it lowers the cost.
        let cost = |x: &[f64; NP]| -> f64 {
            let mut c = ((x[6] - prior.0) / prior.1).powi(2);
            for s in 0..2 {
                for ch in 0..CHANNELS {
                    if used[ch] {
                        c += w[ch] * row(pos, x, s, ch).0.powi(2);
                    }
                }
            }
            c
        };
        let mut cur = cost(&x);
        let mut lambda = 1e-3;
        for _ in 0..40 {
            let (h, g) = normal(pos, &x, w, used, prior);
            let mut accepted = false;
            for _ in 0..12 {
                let mut hd = h.clone();
                for p in 0..NP {
                    hd[(p, p)] += lambda * h[(p, p)].max(1e-12);
                }
                let Some(hi) = inverse_spd(&hd) else {
                    lambda *= 10.0;
                    continue;
                };
                let st = hi.mul_vec(&g);
                // At most 3 deg of direction and a factor e^0.5 of range per step.
                let big = st[..4].iter().map(|v| v.abs()).fold(0.0, f64::max) / 3f64.to_radians();
                let k = 1.0 / big.max(st[6].abs() / 0.5).max(1.0);
                let mut x1 = x;
                for p in 0..NP {
                    x1[p] += k * st[p];
                }
                let c1 = cost(&x1);
                if c1.is_finite() && c1 <= cur {
                    let small = st[..4].iter().map(|v| v.abs()).sum::<f64>() * k < 1e-12 && (k * st[6]).abs() < 1e-9;
                    x = x1;
                    cur = c1;
                    lambda = (lambda / 3.0).max(1e-9);
                    accepted = !small;
                    break;
                }
                lambda *= 4.0;
            }
            if !accepted {
                break;
            }
        }
        x
    };
    let model_var = model.model_sigma_us.powi(2);
    let x = loop {
        let n_used = use_ch.iter().filter(|&&b| b).count();
        if n_used < cfg.min_channels {
            return Err(format!("only {n_used} channels with clean arrivals in both parts"));
        }
        let w = weights(&use_ch);
        let x = fit(&pos0, &w, &use_ch, (ln_r0, sd_ln_r), None);
        let mut worst: Option<(usize, f64)> = None;
        for ch in 0..CHANNELS {
            if !use_ch[ch] {
                continue;
            }
            for s in 0..2 {
                let thr = cfg.outlier_min_us.max(cfg.outlier_k * (picks[s].sigma_us[ch].powi(2) + model_var).sqrt());
                let z = row(&pos0, &x, s, ch).0.abs() / thr;
                if z > 1.0 && worst.map_or(true, |w| z > w.1) {
                    worst = Some((ch, z));
                }
            }
        }
        if std::env::var("PACAL_MOTION_DEBUG").is_ok_and(|v| v == "1") {
            eprintln!("motion fit: x {:?} R {:.0}; resid e {:?} l {:?}; worst {worst:?}", x[..4].iter().map(|v| (v.to_degrees() * 100.0).round() / 100.0).collect::<Vec<_>>(), x[6].exp(),
                (0..CHANNELS).map(|ch| use_ch[ch].then(|| (row(&pos0, &x, 0, ch).0 * 10.0).round() / 10.0)).collect::<Vec<_>>(), (0..CHANNELS).map(|ch| use_ch[ch].then(|| (row(&pos0, &x, 1, ch).0 * 10.0).round() / 10.0)).collect::<Vec<_>>());
        }
        match worst {
            Some((ch, _)) => use_ch[ch] = false,
            None => break x,
        }
    };
    let n_used = use_ch.iter().filter(|&&b| b).count();
    let w = weights(&use_ch);
    let th = [[x[0], x[1]], [x[2], x[3]]];
    let res: Vec<[f64; CHANNELS]> = (0..2).map(|s| std::array::from_fn(|ch| if use_ch[ch] { row(&pos0, &x, s, ch).0 } else { 0.0 })).collect();
    let range = x[6].exp();
    // Covariance: sandwich with each segment's own arrival sigmas, the range prior as an observation.
    let (h, _) = normal(&pos0, &x, &w, &use_ch, (ln_r0, sd_ln_r));
    let hi = inverse_spd(&h).ok_or("singular fit")?;
    let mut meat = Mat::zeros(NP, NP);
    for s in 0..2 {
        for ch in 0..CHANNELS {
            if !use_ch[ch] {
                continue;
            }
            let (_, j) = row(&pos0, &x, s, ch);
            let v = w[ch] * w[ch] * picks[s].sigma_us[ch].powi(2);
            for p in 0..NP {
                for q in 0..NP {
                    meat[(p, q)] += v * j[p] * j[q];
                }
            }
        }
    }
    meat[(6, 6)] += 1.0 / (sd_ln_r * sd_ln_r);
    let cov = hi.mul(&meat).mul(&hi);
    let block = |a: usize, b: usize| -> [[f64; 2]; 2] { [[cov[(a, b)], cov[(a, b + 1)]], [cov[(a + 1, b)], cov[(a + 1, b + 1)]]] };
    let (ce, cl, cel) = (block(0, 0), block(2, 2), block(0, 2));
    let mut c_noise = [[0.0; 2]; 2];
    for p in 0..2 {
        for q in 0..2 {
            c_noise[p][q] = ce[p][q] + cl[p][q] - cel[p][q] - cel[q][p];
        }
    }
    // Range scale: the arrivals pin the range only as well as the array model
    // allows (a position error of a fraction of a mm moves it by tens of %),
    // and the direction change scales with it in the near field. Its
    // uncertainty is the full call's (which includes the model sigma):
    // C_d += g g' sd^2, g = d(direction change) / d ln R, the rest refitted.
    let d_of = |y: &[f64; NP]| [y[2] - y[0], y[3] - y[1]];
    let d_at = |ln_r: f64| -> [f64; 2] { d_of(&fit(&pos0, &w, &use_ch, (ln_r, 1e-4), Some(x))) };
    let (dp, dm) = (d_at(x[6] + 0.05), d_at(x[6] - 0.05));
    let g_r = [(dp[0] - dm[0]) / 0.1, (dp[1] - dm[1]) / 0.1];
    // Array model: with wrong port positions the pattern of arrival changes a
    // direction change makes is wrong, and the change comes out scaled and
    // rotated by ~1-3 % per mm (constant errors cancel, this does not; it
    // grows with |d|). Linear propagation of a position sigma of the model's
    // timing sigma x c per axis and port (refits with each coordinate moved).
    let sp = (model.model_sigma_us * c_mm).max(0.05);
    let d0 = d_of(&x);
    let mut c_model = [[0.0; 2]; 2];
    for ch in (0..CHANNELS).filter(|&ch| use_ch[ch]) {
        for k in 0..3 {
            let mut pos = pos0;
            pos[ch][k] += 0.5;
            let dd = d_of(&fit(&pos, &w, &use_ch, (ln_r0, sd_ln_r), Some(x)));
            let g = [(dd[0] - d0[0]) / 0.5, (dd[1] - d0[1]) / 0.5];
            for i in 0..2 {
                for j in 0..2 {
                    c_model[i][j] += g[i] * g[j] * sp * sp;
                }
            }
        }
    }
    if std::env::var("PACAL_MOTION_DEBUG").is_ok_and(|v| v == "2") {
        eprintln!("motion range: full call {:.0} mm (sd ln {:.2}, {:.0}..{:.0}); fitted {:.0}; g {:.3},{:.3} deg per ln R", dir.range_mm, sd_ln_r, dir.range_lo_mm, dir.range_hi_mm, x[6].exp(), g_r[0].to_degrees(), g_r[1].to_degrees());
    }
    let chi2: f64 = (0..CHANNELS).filter(|&ch| use_ch[ch]).map(|ch| w[ch] * (res[1][ch] - res[0][ch]).powi(2)).sum();
    let dof = n_used.saturating_sub(3).max(1);
    let chi2_dof = chi2 / dof as f64;
    let k = chi2_dof.max(1.0);
    let d = [(th[1][0] - th[0][0]).to_degrees(), (th[1][1] - th[0][1]).to_degrees()];
    let noise_deg = deg2(&c_noise);
    let c_range = deg2(&[[g_r[0] * g_r[0] * sd_ln_r * sd_ln_r, g_r[0] * g_r[1] * sd_ln_r * sd_ln_r], [g_r[0] * g_r[1] * sd_ln_r * sd_ln_r, g_r[1] * g_r[1] * sd_ln_r * sd_ln_r]]);
    let c_model = deg2(&c_model);
    let cov_deg: [[f64; 2]; 2] = std::array::from_fn(|i| std::array::from_fn(|j| noise_deg[i][j] * k + c_range[i][j] + c_model[i][j]));
    let dt_s = seg_info[1].1 - seg_info[0].1;
    let raw = delta_of(d, cov_deg, noise_deg, dt_s, dir.az_deg, dir.el_deg);

    let segments: Vec<MotionSegment> = (0..2)
        .map(|s| {
            let (band, centre, rms_hz, t0, t1) = seg_info[s];
            let u = unit_at(u0, e1, e2, th[s]);
            let (az, el) = az_el_of(u);
            let cd = deg2(if s == 0 { &ce } else { &cl });
            let ell = ellipse_of(&cd);
            let used_a: Vec<f64> = (0..CHANNELS).filter(|&ch| use_ch[ch]).map(|ch| a_us[s][ch]).collect();
            let mean = used_a.iter().sum::<f64>() / used_a.len().max(1) as f64;
            let mut snrs: Vec<f64> = (0..CHANNELS).filter(|&ch| use_ch[ch]).map(|ch| 20.0 * picks[s].snr[ch].max(1e-9).log10()).collect();
            snrs.sort_by(|a, b| a.partial_cmp(b).unwrap());
            let rms = ((0..CHANNELS).filter(|&ch| use_ch[ch]).map(|ch| res[s][ch].powi(2)).sum::<f64>() / n_used as f64).sqrt();
            MotionSegment {
                t0_ms: t0 * 1e3,
                t1_ms: t1.min(dur) * 1e3,
                centre_ms: centre * 1e3,
                band_hz: band,
                rms_hz,
                az_deg: az,
                el_deg: el,
                cone68_deg: 1.515 * ell.major_deg,
                cone95_deg: 2.448 * ell.major_deg,
                ellipse: ell,
                snr_db: snrs.get(snrs.len() / 2).copied().unwrap_or(0.0),
                channels: n_used,
                arrival_us: std::array::from_fn(|ch| use_ch[ch].then(|| a_us[s][ch] - mean)),
                sigma_us: std::array::from_fn(|ch| use_ch[ch].then_some(picks[s].sigma_us[ch])),
                resid_us: std::array::from_fn(|ch| use_ch[ch].then_some(res[s][ch])),
                rms_us: rms,
            }
        })
        .collect();
    let [seg_e, seg_l]: [MotionSegment; 2] = segments.try_into().map_err(|_| "segments".to_string())?;
    let sample = BiasSample { az_deg: dir.az_deg, el_deg: dir.el_deg, d_deg: d, cov_deg2: cov_deg };
    Ok(MotionEstimate {
        call: call.label(),
        duration_ms: dur * 1e3,
        fraction: f,
        segments: [seg_e, seg_l],
        dt_ms: dt_s * 1e3,
        dt_nominal_ms: (1.0 - f) * dur * 1e3,
        same_spectrum,
        note,
        az_deg: dir.az_deg,
        el_deg: dir.el_deg,
        range_mm: range,
        chi2_dof,
        dof,
        channels_used: use_ch,
        delta: raw.clone(),
        raw,
        bias: None,
        sample,
        compute_ms: t_start.elapsed().as_secs_f64() * 1e3,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fraction_snapping_and_notes() {
        let s = CallSpec::preset("motion90").unwrap();
        assert_eq!(effective_fraction(&s, 0.33), 1.0 / 3.0);
        assert_eq!(effective_fraction(&s, 0.30), 0.30);
        assert_eq!(effective_fraction(&s, 0.05), MIN_FRACTION);
        assert_eq!(effective_fraction(&s, 0.9), MAX_FRACTION);
        assert!(spectrum_note(&s, 1.0 / 3.0).0);
        assert!(!spectrum_note(&s, 0.3).0 && spectrum_note(&s, 0.3).1.is_some());
        assert!(!spectrum_note(&CallSpec::default(), 1.0 / 3.0).0);
        assert!(spectrum_note(&CallSpec::preset("noise").unwrap(), 1.0 / 3.0).0);
    }

    /// Timing centres: a sweep's third is centred where its squared
    /// derivative (frequency^2) weighs most; identical sweeps are exactly a
    /// sweep apart.
    #[test]
    fn timing_centres() {
        let fs = 24_000.0;
        let mut p = FftPlanner::new();
        let c = CallSpec::preset("motion90").unwrap();
        let t = c.synth(fs);
        let l = (0.03 * fs) as usize;
        let (a, _) = timing_centre(&mut p, &t[..=l], fs, c.band());
        let (b, _) = timing_centre(&mut p, &t[2 * l..], fs, c.band());
        assert!(a > 0.017 && a < 0.022, "centre {a}");
        assert!((b + 0.06 - a - 0.06).abs() < 2e-5, "{a} {b}");
        // Default chirp, f = 1/3: the end tapers pull the centres inward.
        let ch = CallSpec::default();
        let t = ch.synth(fs);
        let l = (0.05 / 3.0 * fs).round() as usize;
        let off = (0.05 * 2.0 / 3.0 * fs).round() as usize;
        let (a, _) = timing_centre(&mut p, &t[..=l], fs, ch.inst_band(0.0, 0.0167));
        let (b, _) = timing_centre(&mut p, &t[off..], fs, ch.inst_band(0.0333, 0.05));
        let dt = off as f64 / fs + b - a;
        assert!(dt > 0.027 && dt < 0.0334, "dt {dt}");
    }

    /// The noise call's first and last thirds are statistically the same
    /// spectrum (all 64 tones in both), unlike a chirp's: their RMS
    /// frequencies (what weights the arrival estimate) differ by a few Hz
    /// at random over seeds, against 5 kHz for the chirp. At f = 0.1 the
    /// tones are not resolved and the parts differ more.
    #[test]
    fn noise_thirds_are_equivalent() {
        let fs = 24_000.0;
        let mut p = FftPlanner::new();
        let parts = |c: &CallSpec, f: f64, p: &mut FftPlanner<f64>| -> (f64, f64) {
            let t = c.synth(fs);
            let d = c.duration();
            let l = (f * d * fs).round() as usize;
            let off = ((1.0 - f) * d * fs).round() as usize;
            (timing_centre(p, &t[..=l], fs, c.band()).1, timing_centre(p, &t[off..], fs, c.band()).1)
        };
        for (f, tol) in [(1.0 / 3.0, 60.0), (0.1, 400.0)] {
            let d: Vec<f64> = (1..=30u32)
                .map(|seed| {
                    let (a, b) = parts(&CallSpec::Noise { f0: 2000.0, f1: 10_000.0, dur: 0.09, seed }, f, &mut p);
                    b - a
                })
                .collect();
            let n = d.len() as f64;
            let mean = d.iter().sum::<f64>() / n;
            let sd = (d.iter().map(|x| (x - mean).powi(2)).sum::<f64>() / (n - 1.0)).sqrt();
            eprintln!("noise 90 ms, f {f:.2}: late - early RMS frequency {mean:+.1} Hz mean, {sd:.1} Hz sd over 30 seeds");
            assert!(mean.abs() < 4.0 * sd / n.sqrt() + 5.0 && sd < tol, "f {f}: mean {mean} sd {sd}");
        }
        let (a, b) = parts(&CallSpec::Chirp { f0: 2000.0, f1: 10_000.0, dur: 0.09 }, 1.0 / 3.0, &mut p);
        assert!(b - a > 4000.0, "chirp {a} {b}");
        let (a, b) = parts(&CallSpec::preset("motion90").unwrap(), 1.0 / 3.0, &mut p);
        assert!((b - a).abs() < 1e-6, "sweeps {a} {b}");
    }

    #[test]
    fn delta_numbers() {
        // 1 deg along increasing elevation at az 90 (pointing +Y): on the sky
        // plot that is toward the centre, i.e. down (bearing 180).
        let d = delta_of([0.0, 1.0], [[0.01, 0.0], [0.0, 0.01]], [[0.01, 0.0], [0.0, 0.01]], 0.05, 90.0, 30.0);
        assert!((d.angle_deg - 1.0).abs() < 1e-12 && (d.sigma_deg - 0.1).abs() < 1e-12);
        assert!((d.significance - 10.0).abs() < 1e-9 && (d.mahalanobis - 10.0).abs() < 1e-9);
        assert!((d.rate_deg_s - 20.0).abs() < 1e-9 && (d.rate_sigma_deg_s - 2.0).abs() < 1e-9);
        assert!((d.bearing_deg - 180.0).abs() < 1e-9, "{}", d.bearing_deg);
        // Increasing azimuth at az 0 (+X): counter-clockwise on the plot, i.e. up (+Y).
        let d = delta_of([1.0, 0.0], [[0.01, 0.0], [0.0, 0.01]], [[0.01, 0.0], [0.0, 0.01]], 0.05, 0.0, 30.0);
        assert!(d.bearing_deg.min(360.0 - d.bearing_deg) < 1e-9, "{}", d.bearing_deg);
        // Bias: mean of the near samples, their scatter / n as its covariance.
        let s = |az: f64, d: [f64; 2]| BiasSample { az_deg: az, el_deg: 40.0, d_deg: d, cov_deg2: [[0.0001, 0.0], [0.0, 0.0001]] };
        let samples = vec![s(10.0, [0.1, 0.2]), s(12.0, [0.3, 0.2]), s(14.0, [0.2, 0.5]), s(200.0, [5.0, 5.0])];
        let b = bias_from(&samples, 12.0, 40.0).unwrap();
        assert!(b.near && b.n == 3);
        assert!((b.d_deg[0] - 0.2).abs() < 1e-12 && (b.d_deg[1] - 0.3).abs() < 1e-12);
        assert!((b.cov_deg2[0][0] - 0.01 / 3.0).abs() < 1e-12);
        let far = bias_from(&samples, 100.0, 40.0).unwrap();
        assert!(!far.near && far.n == 4);
    }
}
