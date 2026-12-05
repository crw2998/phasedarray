//! Joint self-calibration: microphone positions, per-channel delays and every
//! call's source position and emission time, from relative arrival times only.
//!
//! Model (units mm, us):  a_ik = t_k + |s_k - m_i| / c + d_i + noise
//!
//! * a_ik: arrival of call k at channel i (relative, from [`crate::tdoa`]).
//! * m_i = m0_i + (N p)_i: nominal CAD port + correction. N (24x18) spans the
//!   corrections with no net translation or rotation (the gauge, see
//!   [`crate::geometry::Gauge`]): the result is in the CAD frame, best fit to
//!   nominal. Without this the problem is singular (TDOAs are invariant to
//!   moving and rotating array and sources together).
//! * d = M q: zero-mean channel delays (a common delay is indistinguishable
//!   from the emission time).
//! * s_k, t_k: nuisance parameters, never measured. A weak log-range prior
//!   (1 m, x/e^1.5) keeps far-field calls' range/emission-time ambiguity
//!   well-conditioned; it does not bias directions.
//! * Priors: p ~ N(0, sigma_pos^2) per component, q ~ N(0, sigma_delay^2): the
//!   CAD geometry as prior; with good data they are negligible.
//! * Robust Cauchy loss (scale 2.5 sigma) against reflections and wrong peaks;
//!   sigma re-estimated from the residual MAD; calls whose residual RMS exceeds
//!   4 sigma are dropped and the problem re-solved.
//!
//! Solved by Levenberg-Marquardt on the normal equations with the per-call
//! 4x4 blocks eliminated by a Schur complement (bundle adjustment). The
//! covariance of (p, q) is the inverse Schur complement at convergence, scaled
//! by the robust sigma; it is mapped back to per-mic 3x3 position covariances
//! and delay variances. Sound speed c is fixed from the entered temperature
//! (1 C error = 0.17 % scale, < 0.13 mm at the array edge).

use crate::geometry::{dist, Gauge, Geometry};
use crate::linalg::{inverse_spd, solve_spd, Mat};
use pacal_proto::CHANNELS;
use serde::{Deserialize, Serialize};

const NP: usize = 18;
const NQ: usize = 7;
const NX: usize = NP + NQ;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SolverConfig {
    pub c_mm_per_us: f64,
    pub sigma_pos_prior_mm: f64,
    pub sigma_delay_prior_us: f64,
    pub cauchy_k: f64,
    pub max_iter: usize,
    pub min_calls: usize,
    pub outlier_factor: f64,
    /// Weak log-normal prior on each call's source range (median, ln sd):
    /// the data barely fix a source's range, so this centre also decides how
    /// much wavefront curvature the solved delays and positions absorb.
    #[serde(default = "default_range_prior_mm")]
    pub range_prior_mm: f64,
    #[serde(default = "default_range_prior_ln_sd")]
    pub range_prior_ln_sd: f64,
}

fn default_range_prior_mm() -> f64 {
    RANGE_PRIOR_MM
}

fn default_range_prior_ln_sd() -> f64 {
    RANGE_PRIOR_LN_SD
}

impl Default for SolverConfig {
    fn default() -> Self {
        Self {
            c_mm_per_us: crate::geometry::sound_speed_mm_per_us(20.0),
            sigma_pos_prior_mm: 3.0,
            sigma_delay_prior_us: 25.0,
            cauchy_k: 2.5,
            max_iter: 200,
            min_calls: 8,
            outlier_factor: 4.0,
            range_prior_mm: RANGE_PRIOR_MM,
            range_prior_ln_sd: RANGE_PRIOR_LN_SD,
        }
    }
}

/// One call's measurements.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CallObs {
    pub a_us: [f64; CHANNELS],
    pub valid: [bool; CHANNELS],
    /// Relative weight (e.g. from the call's pair-closure sigma); 1 = typical.
    pub weight: f64,
    /// Initial source position (e.g. from the direction estimate), mm.
    pub init_source_mm: [f64; 3],
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MicResult {
    pub channel: usize,
    pub port: String,
    pub station: u32,
    pub nominal_mm: [f64; 3],
    pub position_mm: [f64; 3],
    pub delta_mm: [f64; 3],
    /// 1-sigma per axis, mm.
    pub sigma_mm: [f64; 3],
    pub cov_mm2: [[f64; 3]; 3],
    pub delay_us: f64,
    pub sigma_delay_us: f64,
    /// Robust RMS of this channel's residuals, us.
    pub residual_rms_us: f64,
    /// Posterior sigma > 0.7 x prior sigma: the data hardly constrain this.
    pub prior_dominated: bool,
    /// Posterior correlation of this mic's z correction with its channel
    /// delay (a higher port and a later channel look alike when all sources
    /// are above the array).
    #[serde(default)]
    pub corr_z_delay: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Solution {
    pub mics: Vec<MicResult>,
    pub sources_mm: Vec<[f64; 3]>,
    pub emission_us: Vec<f64>,
    pub call_rms_us: Vec<f64>,
    pub call_used: Vec<bool>,
    /// Robust per-observation noise sigma, us.
    pub sigma_us: f64,
    /// Inlier RMS (unweighted) of used calls, us.
    pub rms_us: f64,
    pub n_calls_used: usize,
    pub n_obs: usize,
    pub iterations: usize,
    pub converged: bool,
    pub c_mm_per_us: f64,
    pub max_sigma_pos_mm: f64,
    pub max_sigma_delay_us: f64,
    /// Fraction of observations with Cauchy weight < 0.5 (outliers).
    pub outlier_fraction: f64,
    /// Per-channel timing std implied by the calibration covariance, us
    /// (used as model sigma for direction estimates).
    pub model_sigma_us: f64,
    pub warnings: Vec<String>,
}

#[derive(Debug, Clone, PartialEq)]
pub enum SolveError {
    TooFewCalls(usize),
    Singular,
}

impl std::fmt::Display for SolveError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            SolveError::TooFewCalls(n) => write!(f, "need more calls (have {n})"),
            SolveError::Singular => write!(f, "normal equations singular"),
        }
    }
}

struct Problem<'a> {
    m0: [[f64; 3]; CHANNELS],
    nrow: Vec<Mat>, // per mic, 3 x NP
    mrow: Vec<Vec<f64>>, // per mic, NQ
    gauge: Gauge,
    cen: [f64; 3],
    cfg: &'a SolverConfig,
}

#[derive(Clone)]
struct State {
    x: Vec<f64>,           // NX
    y: Vec<[f64; 4]>,      // per call: s(3), t
}

const RANGE_PRIOR_MM: f64 = 1000.0;
const RANGE_PRIOR_LN_SD: f64 = 1.5;

impl<'a> Problem<'a> {
    fn new(geom: &Geometry, cfg: &'a SolverConfig) -> Self {
        let gauge = Gauge::new(geom);
        let mut m0 = [[0.0; 3]; CHANNELS];
        for (i, m) in geom.mics.iter().enumerate() {
            m0[i] = m.pos_mm;
        }
        let nrow = (0..CHANNELS)
            .map(|i| {
                let mut r = Mat::zeros(3, NP);
                for k in 0..3 {
                    for j in 0..NP {
                        r[(k, j)] = gauge.pos_basis[(3 * i + k, j)];
                    }
                }
                r
            })
            .collect();
        let mrow = (0..CHANNELS).map(|i| (0..NQ).map(|j| gauge.delay_basis[(i, j)]).collect()).collect();
        Self { m0, nrow, mrow, cen: geom.centroid(), gauge, cfg }
    }

    fn mic_pos(&self, x: &[f64]) -> [[f64; 3]; CHANNELS] {
        let mut m = self.m0;
        for i in 0..CHANNELS {
            let r = self.nrow[i].mul_vec(&x[..NP]);
            for k in 0..3 {
                m[i][k] += r[k];
            }
        }
        m
    }
    fn delays(&self, x: &[f64]) -> [f64; CHANNELS] {
        let mut d = [0.0; CHANNELS];
        for i in 0..CHANNELS {
            d[i] = self.mrow[i].iter().zip(&x[NP..]).map(|(a, b)| a * b).sum();
        }
        d
    }

    fn residual(&self, m: &[[f64; 3]; CHANNELS], d: &[f64; CHANNELS], obs: &CallObs, y: &[f64; 4], i: usize) -> f64 {
        let s = [y[0], y[1], y[2]];
        obs.a_us[i] - y[3] - dist(s, m[i]) / self.cfg.c_mm_per_us - d[i]
    }

    fn range_prior(&self, y: &[f64; 4]) -> (f64, [f64; 3]) {
        let v = [y[0] - self.cen[0], y[1] - self.cen[1], y[2] - self.cen[2]];
        let r2 = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).max(1.0);
        let sd = self.cfg.range_prior_ln_sd;
        let res = (0.5 * r2.ln() - self.cfg.range_prior_mm.ln()) / sd;
        let g = [v[0] / (r2 * sd), v[1] / (r2 * sd), v[2] / (r2 * sd)];
        (res, g)
    }

    fn cauchy_rho(&self, z: f64) -> f64 {
        let k = self.cfg.cauchy_k;
        0.5 * k * k * (1.0 + (z / k).powi(2)).ln()
    }
    fn cauchy_w(&self, z: f64) -> f64 {
        1.0 / (1.0 + (z / self.cfg.cauchy_k).powi(2))
    }

    fn cost(&self, st: &State, obs: &[CallObs], used: &[bool], sigma: f64) -> f64 {
        let m = self.mic_pos(&st.x);
        let d = self.delays(&st.x);
        let mut c = 0.0;
        for (k, o) in obs.iter().enumerate() {
            if !used[k] {
                continue;
            }
            for i in 0..CHANNELS {
                if o.valid[i] {
                    let z = self.residual(&m, &d, o, &st.y[k], i) / sigma * o.weight.sqrt();
                    c += self.cauchy_rho(z);
                }
            }
            c += 0.5 * self.range_prior(&st.y[k]).0.powi(2);
        }
        for j in 0..NP {
            c += 0.5 * (st.x[j] / self.cfg.sigma_pos_prior_mm).powi(2);
        }
        for j in 0..NQ {
            c += 0.5 * (st.x[NP + j] / self.cfg.sigma_delay_prior_us).powi(2);
        }
        c
    }

    /// Gauss-Newton normal equations at `st` (robust weights at the current
    /// residuals, or unit weights if `unit_weights`).
    #[allow(clippy::type_complexity)]
    fn normal(
        &self,
        st: &State,
        obs: &[CallObs],
        used: &[bool],
        sigma: f64,
        unit_weights: bool,
    ) -> (Mat, Vec<f64>, Vec<Mat>, Vec<Mat>, Vec<[f64; 4]>) {
        let m = self.mic_pos(&st.x);
        let d = self.delays(&st.x);
        let c = self.cfg.c_mm_per_us;
        let mut hxx = Mat::zeros(NX, NX);
        let mut gx = vec![0.0; NX];
        let mut hyy = Vec::with_capacity(obs.len());
        let mut hxy = Vec::with_capacity(obs.len());
        let mut gy = Vec::with_capacity(obs.len());
        let mut jx = [0.0; NX];
        for (k, o) in obs.iter().enumerate() {
            let mut hy = Mat::zeros(4, 4);
            let mut hxk = Mat::zeros(NX, 4);
            let mut g4 = [0.0; 4];
            if used[k] {
                let y = &st.y[k];
                let s = [y[0], y[1], y[2]];
                for i in 0..CHANNELS {
                    if !o.valid[i] {
                        continue;
                    }
                    let r = self.residual(&m, &d, o, y, i);
                    let z = r / sigma * o.weight.sqrt();
                    let w = if unit_weights { 1.0 } else { self.cauchy_w(z) } * o.weight / (sigma * sigma);
                    let rr = dist(s, m[i]).max(1e-9);
                    let u = [(s[0] - m[i][0]) / rr, (s[1] - m[i][1]) / rr, (s[2] - m[i][2]) / rr];
                    // d r / d p = (u/c)^T N_i ; d r / d q = -M_i
                    for j in 0..NP {
                        jx[j] = (u[0] * self.nrow[i][(0, j)] + u[1] * self.nrow[i][(1, j)] + u[2] * self.nrow[i][(2, j)]) / c;
                    }
                    for j in 0..NQ {
                        jx[NP + j] = -self.mrow[i][j];
                    }
                    let jy = [-u[0] / c, -u[1] / c, -u[2] / c, -1.0];
                    for a in 0..NX {
                        let wa = w * jx[a];
                        if wa == 0.0 {
                            continue;
                        }
                        gx[a] += wa * r;
                        for b in a..NX {
                            hxx.a[a * NX + b] += wa * jx[b];
                        }
                        for b in 0..4 {
                            hxk[(a, b)] += wa * jy[b];
                        }
                    }
                    for a in 0..4 {
                        g4[a] += w * jy[a] * r;
                        for b in 0..4 {
                            hy[(a, b)] += w * jy[a] * jy[b];
                        }
                    }
                }
                let (pr, pg) = self.range_prior(y);
                for a in 0..3 {
                    g4[a] += pg[a] * pr;
                    for b in 0..3 {
                        hy[(a, b)] += pg[a] * pg[b];
                    }
                }
            } else {
                for a in 0..4 {
                    hy[(a, a)] = 1.0;
                }
            }
            hyy.push(hy);
            hxy.push(hxk);
            gy.push(g4);
        }
        for a in 0..NX {
            for b in 0..a {
                hxx.a[a * NX + b] = hxx.a[b * NX + a];
            }
        }
        for j in 0..NP {
            let w = 1.0 / self.cfg.sigma_pos_prior_mm.powi(2);
            hxx[(j, j)] += w;
            gx[j] += w * st.x[j];
        }
        for j in 0..NQ {
            let w = 1.0 / self.cfg.sigma_delay_prior_us.powi(2);
            hxx[(NP + j, NP + j)] += w;
            gx[NP + j] += w * st.x[NP + j];
        }
        (hxx, gx, hyy, hxy, gy)
    }

    /// Schur complement S = Hxx - sum Hxy Hyy^-1 Hxy^T (with damping lambda).
    fn schur(hxx: &Mat, hyy: &[Mat], hxy: &[Mat], lambda: f64) -> Option<(Mat, Vec<Mat>)> {
        let mut s = hxx.clone();
        for a in 0..NX {
            s[(a, a)] += lambda * hxx[(a, a)].max(1e-12);
        }
        let mut hinv = Vec::with_capacity(hyy.len());
        for (hy, hx) in hyy.iter().zip(hxy) {
            let mut hd = hy.clone();
            for a in 0..4 {
                hd[(a, a)] += lambda * hy[(a, a)].max(1e-12) + 1e-12;
            }
            let inv = inverse_spd(&hd)?;
            // S -= Hx inv Hx^T
            let t = hx.mul(&inv); // NX x 4
            for a in 0..NX {
                for b in 0..NX {
                    let mut v = 0.0;
                    for k in 0..4 {
                        v += t[(a, k)] * hx[(b, k)];
                    }
                    s.a[a * NX + b] -= v;
                }
            }
            hinv.push(inv);
        }
        Some((s, hinv))
    }
}

/// Least-squares source and emission-time refinement for a single call with
/// the array fixed (used to polish initial guesses).
fn polish_source(p: &Problem, m: &[[f64; 3]; CHANNELS], d: &[f64; CHANNELS], o: &CallObs, y: &mut [f64; 4]) {
    let c = p.cfg.c_mm_per_us;
    // Initial emission time: mean residual.
    let mut n: f64 = 0.0;
    let mut sum = 0.0;
    for i in 0..CHANNELS {
        if o.valid[i] {
            sum += o.a_us[i] - dist([y[0], y[1], y[2]], m[i]) / c - d[i];
            n += 1.0;
        }
    }
    y[3] = sum / n.max(1.0);
    for _ in 0..10 {
        let mut h = Mat::zeros(4, 4);
        let mut g = [0.0; 4];
        let s = [y[0], y[1], y[2]];
        for i in 0..CHANNELS {
            if !o.valid[i] {
                continue;
            }
            let r = o.a_us[i] - y[3] - dist(s, m[i]) / c - d[i];
            let rr = dist(s, m[i]).max(1e-9);
            let jy = [-(s[0] - m[i][0]) / rr / c, -(s[1] - m[i][1]) / rr / c, -(s[2] - m[i][2]) / rr / c, -1.0];
            for a in 0..4 {
                g[a] += jy[a] * r;
                for b in 0..4 {
                    h[(a, b)] += jy[a] * jy[b];
                }
            }
        }
        let (pr, pg) = p.range_prior(y);
        // Scale the range prior to the data's ~1 us units.
        for a in 0..3 {
            g[a] += pg[a] * pr;
            for b in 0..3 {
                h[(a, b)] += pg[a] * pg[b];
            }
        }
        for a in 0..4 {
            h[(a, a)] *= 1.0 + 1e-3;
            h[(a, a)] += 1e-12;
        }
        let Some(step) = solve_spd(&h, &g.iter().map(|v| -v).collect::<Vec<_>>()) else { return };
        for a in 0..4 {
            y[a] += step[a];
        }
        if step[..3].iter().map(|v| v.abs()).sum::<f64>() < 1e-3 {
            break;
        }
    }
}

/// Run the self-calibration.
pub fn solve(geom: &Geometry, obs: &[CallObs], cfg: &SolverConfig) -> Result<Solution, SolveError> {
    let p = Problem::new(geom, cfg);
    let nk = obs.len();
    let usable = obs.iter().filter(|o| o.valid.iter().filter(|&&v| v).count() >= 5).count();
    if usable < cfg.min_calls {
        return Err(SolveError::TooFewCalls(usable));
    }
    let mut used: Vec<bool> = obs.iter().map(|o| o.valid.iter().filter(|&&v| v).count() >= 5).collect();
    let mut st = State { x: vec![0.0; NX], y: obs.iter().map(|o| [o.init_source_mm[0], o.init_source_mm[1], o.init_source_mm[2], 0.0]).collect() };
    {
        let m = p.mic_pos(&st.x);
        let d = p.delays(&st.x);
        for k in 0..nk {
            let mut y = st.y[k];
            polish_source(&p, &m, &d, &obs[k], &mut y);
            st.y[k] = y;
        }
    }
    let mut sigma: f64 = 3.0;
    let mut iterations = 0;
    let mut converged = false;
    let mut warnings = Vec::new();
    for round in 0..8 {
        // Inner LM at fixed sigma.
        let mut lambda = 1e-3;
        let mut cost = p.cost(&st, obs, &used, sigma);
        let mut inner_converged = false;
        for _ in 0..cfg.max_iter {
            iterations += 1;
            let (hxx, gx, hyy, hxy, gy) = p.normal(&st, obs, &used, sigma, false);
            let mut accepted = false;
            for _ in 0..12 {
                let Some((s, hinv)) = Problem::schur(&hxx, &hyy, &hxy, lambda) else {
                    lambda *= 10.0;
                    continue;
                };
                // rhs = -gx + sum Hxy Hyy^-1 gy
                let mut rhs: Vec<f64> = gx.iter().map(|v| -v).collect();
                for k in 0..nk {
                    let t = hinv[k].mul_vec(&gy[k]);
                    let v = hxy[k].mul_vec(&t);
                    for a in 0..NX {
                        rhs[a] += v[a];
                    }
                }
                let Some(dx) = solve_spd(&s, &rhs) else {
                    lambda *= 10.0;
                    continue;
                };
                let mut trial = st.clone();
                for a in 0..NX {
                    trial.x[a] += dx[a];
                }
                for k in 0..nk {
                    // dy = Hyy^-1 (-gy - Hxy^T dx)
                    let mut b = [0.0; 4];
                    for q in 0..4 {
                        b[q] = -gy[k][q];
                        for a in 0..NX {
                            b[q] -= hxy[k][(a, q)] * dx[a];
                        }
                    }
                    let dy = hinv[k].mul_vec(&b);
                    for q in 0..4 {
                        trial.y[k][q] += dy[q];
                    }
                }
                let new_cost = p.cost(&trial, obs, &used, sigma);
                if new_cost.is_finite() && new_cost <= cost {
                    let rel = (cost - new_cost) / cost.max(1e-12);
                    let step: f64 = dx.iter().map(|v| v * v).sum::<f64>().sqrt();
                    st = trial;
                    cost = new_cost;
                    lambda = (lambda / 3.0).max(1e-9);
                    accepted = true;
                    if rel < 1e-10 || step < 1e-7 {
                        inner_converged = true;
                    }
                    break;
                }
                lambda *= 4.0;
            }
            if !accepted || inner_converged {
                inner_converged = true;
                break;
            }
        }
        // Re-estimate sigma from residuals of used calls.
        let m = p.mic_pos(&st.x);
        let d = p.delays(&st.x);
        let mut absr = Vec::new();
        for (k, o) in obs.iter().enumerate() {
            if used[k] {
                for i in 0..CHANNELS {
                    if o.valid[i] {
                        absr.push((p.residual(&m, &d, o, &st.y[k], i) * o.weight.sqrt()).abs());
                    }
                }
            }
        }
        let n = absr.len() as f64;
        let ncalls = used.iter().filter(|&&u| u).count() as f64;
        let dof = (n - 4.0 * ncalls - NX as f64).max(1.0);
        let new_sigma = (1.4826 * crate::dsp::median(&absr) * (n / dof).sqrt()).max(0.05);
        // Drop calls whose residuals are far out (wrong peaks on many channels).
        let mut dropped = 0;
        if round >= 1 {
            for (k, o) in obs.iter().enumerate() {
                if !used[k] {
                    continue;
                }
                // Median |residual| is robust to one bad channel (the Cauchy
                // loss handles that); a high median means the call is wrong.
                let rs: Vec<f64> = (0..CHANNELS).filter(|&i| o.valid[i]).map(|i| p.residual(&m, &d, o, &st.y[k], i).abs()).collect();
                let med = crate::dsp::median(&rs);
                if med * o.weight.sqrt() > cfg.outlier_factor * new_sigma {
                    used[k] = false;
                    dropped += 1;
                }
            }
        }
        let changed = (new_sigma - sigma).abs() / sigma > 0.02 || dropped > 0;
        sigma = new_sigma;
        if !changed && inner_converged && round >= 1 {
            converged = true;
            break;
        }
        let nused = used.iter().filter(|&&u| u).count();
        if nused < cfg.min_calls {
            return Err(SolveError::TooFewCalls(nused));
        }
    }
    if !converged {
        warnings.push("solver did not fully converge (iteration limit)".into());
    }

    // Covariance at the solution.
    let (hxx, _gx, hyy, hxy, _gy) = p.normal(&st, obs, &used, sigma, false);
    let (s, _) = Problem::schur(&hxx, &hyy, &hxy, 0.0).ok_or(SolveError::Singular)?;
    let cov = inverse_spd(&s).ok_or(SolveError::Singular)?;
    let m = p.mic_pos(&st.x);
    let d = p.delays(&st.x);
    let mut mics = Vec::new();
    let mut per_chan_res: Vec<Vec<f64>> = vec![Vec::new(); CHANNELS];
    let mut call_rms = vec![0.0; nk];
    let mut all_in = Vec::new();
    let mut outliers = 0usize;
    let mut nobs = 0usize;
    for (k, o) in obs.iter().enumerate() {
        let rs: Vec<(usize, f64)> = (0..CHANNELS).filter(|&i| o.valid[i]).map(|i| (i, p.residual(&m, &d, o, &st.y[k], i))).collect();
        call_rms[k] = (rs.iter().map(|r| r.1 * r.1).sum::<f64>() / rs.len().max(1) as f64).sqrt();
        if used[k] {
            for &(i, r) in &rs {
                per_chan_res[i].push(r.abs());
                nobs += 1;
                if p.cauchy_w(r / sigma * o.weight.sqrt()) < 0.5 {
                    outliers += 1;
                } else {
                    all_in.push(r);
                }
            }
        }
    }
    let mut max_sp: f64 = 0.0;
    let mut max_sd: f64 = 0.0;
    let mut model_var = 0.0;
    for i in 0..CHANNELS {
        let mut c3 = [[0.0; 3]; 3];
        for a in 0..3 {
            for b in 0..3 {
                let mut v = 0.0;
                for j in 0..NP {
                    for l in 0..NP {
                        v += p.nrow[i][(a, j)] * cov[(j, l)] * p.nrow[i][(b, l)];
                    }
                }
                c3[a][b] = v;
            }
        }
        let mut vd = 0.0;
        for j in 0..NQ {
            for l in 0..NQ {
                vd += p.mrow[i][j] * cov[(NP + j, NP + l)] * p.mrow[i][l];
            }
        }
        let sig = [c3[0][0].max(0.0).sqrt(), c3[1][1].max(0.0).sqrt(), c3[2][2].max(0.0).sqrt()];
        let sd = vd.max(0.0).sqrt();
        let mut czd = 0.0;
        for j in 0..NP {
            for l in 0..NQ {
                czd += p.nrow[i][(2, j)] * cov[(j, NP + l)] * p.mrow[i][l];
            }
        }
        let corr_z_delay = if sig[2] > 0.0 && sd > 0.0 { czd / (sig[2] * sd) } else { 0.0 };
        max_sp = max_sp.max(sig[0]).max(sig[1]).max(sig[2]);
        max_sd = max_sd.max(sd);
        model_var += ((c3[0][0] + c3[1][1] + c3[2][2]) / 3.0) / cfg.c_mm_per_us.powi(2) + vd;
        let prior_dominated = sig.iter().any(|&s| s > 0.7 * cfg.sigma_pos_prior_mm) || sd > 0.7 * cfg.sigma_delay_prior_us;
        let gm = &geom.mics[i];
        let delta = [m[i][0] - gm.pos_mm[0], m[i][1] - gm.pos_mm[1], m[i][2] - gm.pos_mm[2]];
        let rr = &per_chan_res[i];
        let rms = if rr.is_empty() { f64::NAN } else { 1.4826 * crate::dsp::median(rr) };
        if delta.iter().any(|v| v.abs() > 4.0 * cfg.sigma_pos_prior_mm) {
            warnings.push(format!(
                "port {} (station {}) moved {:.1} mm from CAD: check the port-to-slot mapping and the board",
                gm.port,
                gm.station,
                (delta[0].powi(2) + delta[1].powi(2) + delta[2].powi(2)).sqrt()
            ));
        }
        if rr.len() >= 5 && rms > 4.0 * sigma {
            warnings.push(format!("port {} residuals {:.1} us vs {:.1} us typical: check this channel", gm.port, rms, sigma));
        }
        mics.push(MicResult {
            channel: i,
            port: gm.port.clone(),
            station: gm.station,
            nominal_mm: gm.pos_mm,
            position_mm: m[i],
            delta_mm: delta,
            sigma_mm: sig,
            cov_mm2: c3,
            delay_us: d[i],
            sigma_delay_us: sd,
            residual_rms_us: rms,
            prior_dominated,
            corr_z_delay,
        });
    }
    let n_used = used.iter().filter(|&&u| u).count();
    let rms = (all_in.iter().map(|r| r * r).sum::<f64>() / all_in.len().max(1) as f64).sqrt();
    let _ = &p.gauge;
    Ok(Solution {
        mics,
        sources_mm: st.y.iter().map(|y| [y[0], y[1], y[2]]).collect(),
        emission_us: st.y.iter().map(|y| y[3]).collect(),
        call_rms_us: call_rms,
        call_used: used,
        sigma_us: sigma,
        rms_us: rms,
        n_calls_used: n_used,
        n_obs: nobs,
        iterations,
        converged,
        c_mm_per_us: cfg.c_mm_per_us,
        max_sigma_pos_mm: max_sp,
        max_sigma_delay_us: max_sd,
        outlier_fraction: outliers as f64 / nobs.max(1) as f64,
        model_sigma_us: (model_var / CHANNELS as f64).sqrt(),
        warnings,
    })
}

/// Down-weighting for calls whose table/floor echo arrives within the
/// TDOA gate: the echo from a surface `height_mm` below the lowest ports
/// trails the direct sound by 2 h sin(el) / c. Within ~1.6 pulse widths
/// (1/B) it biases the arrival times (see tdoa.rs), so such calls get weight
/// 0.02; between 1.6 and 2.4 widths the weight ramps up to 1.
pub fn reflection_guard_weight(height_mm: f64, el_deg: f64, band: (f64, f64), c_mm_per_us: f64) -> f64 {
    let delay_us = 2.0 * height_mm * el_deg.to_radians().sin().max(0.0) / c_mm_per_us;
    let width_us = 1e6 / (band.1 - band.0);
    let x = delay_us / width_us;
    if x <= 1.6 {
        0.02
    } else if x >= 2.4 {
        1.0
    } else {
        0.02 + 0.98 * (x - 1.6) / 0.8
    }
}

/// Predicted calibration precision for a set of source positions, at the
/// nominal geometry, with per-observation noise `sigma_us` (design analysis:
/// "are these directions enough?"). Returns (max position sigma mm, max delay
/// sigma us, per-mic [sx, sy, sz, sd]).
pub fn predicted_precision(geom: &Geometry, sources_mm: &[[f64; 3]], sigma_us: f64, cfg: &SolverConfig) -> Option<(f64, f64, Vec<[f64; 4]>)> {
    let p = Problem::new(geom, cfg);
    let obs: Vec<CallObs> = sources_mm.iter().map(|&s| CallObs { a_us: [0.0; CHANNELS], valid: [true; CHANNELS], weight: 1.0, init_source_mm: s }).collect();
    let used = vec![true; obs.len()];
    let st = State { x: vec![0.0; NX], y: sources_mm.iter().map(|s| [s[0], s[1], s[2], 0.0]).collect() };
    let (hxx, _, hyy, hxy, _) = p.normal(&st, &obs, &used, sigma_us, true);
    let (s, _) = Problem::schur(&hxx, &hyy, &hxy, 0.0)?;
    let cov = inverse_spd(&s)?;
    let mut per = Vec::new();
    let (mut mp, mut md): (f64, f64) = (0.0, 0.0);
    for i in 0..CHANNELS {
        let mut sig = [0.0; 4];
        for a in 0..3 {
            let mut v = 0.0;
            for j in 0..NP {
                for l in 0..NP {
                    v += p.nrow[i][(a, j)] * cov[(j, l)] * p.nrow[i][(a, l)];
                }
            }
            sig[a] = v.max(0.0).sqrt();
            mp = mp.max(sig[a]);
        }
        let mut vd = 0.0;
        for j in 0..NQ {
            for l in 0..NQ {
                vd += p.mrow[i][j] * cov[(NP + j, NP + l)] * p.mrow[i][l];
            }
        }
        sig[3] = vd.max(0.0).sqrt();
        md = md.max(sig[3]);
        per.push(sig);
    }
    Some((mp, md, per))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::geometry::unit_from_az_el;

    struct Rng(u64);
    impl Rng {
        fn u(&mut self) -> f64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            (self.0 >> 11) as f64 / (1u64 << 53) as f64
        }
        fn g(&mut self) -> f64 {
            let (a, b) = (self.u() + 1e-12, self.u());
            (-2.0 * a.ln()).sqrt() * (2.0 * std::f64::consts::PI * b).cos()
        }
    }

    /// Synthetic arrivals from a perturbed array; checks recovery within the
    /// reported uncertainty, with 10% gross outliers.
    #[test]
    fn recovers_perturbation_from_arrivals() {
        let geom = Geometry::nominal();
        let cfg = SolverConfig::default();
        let gauge = Gauge::new(&geom);
        let mut rng = Rng(42);
        let true_delta: Vec<[f64; 3]> = (0..8).map(|_| [rng.g() * 1.5, rng.g() * 1.5, rng.g() * 1.5]).collect();
        let true_delay: Vec<f64> = (0..8).map(|_| rng.g() * 8.0).collect();
        let cen = geom.centroid();
        let mut obs = Vec::new();
        for _ in 0..80 {
            let az = rng.u() * 360.0;
            let el = 8.0 + rng.u() * 80.0;
            let r = 500.0 + rng.u() * 1500.0;
            let u = unit_from_az_el(az, el);
            let s = [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]];
            let mut a = [0.0; 8];
            for i in 0..8 {
                let m = geom.mics[i].pos_mm;
                let mt = [m[0] + true_delta[i][0], m[1] + true_delta[i][1], m[2] + true_delta[i][2]];
                a[i] = 1234.0 + dist(s, mt) / cfg.c_mm_per_us + true_delay[i] + 0.8 * rng.g();
                if rng.u() < 0.03 {
                    a[i] += 60.0 * (rng.u() - 0.5);
                }
            }
            // Initial guess: direction roughly right (5 deg off), 1 m.
            let ug = unit_from_az_el(az + 4.0, (el + 3.0).min(89.0));
            obs.push(CallObs { a_us: a, valid: [true; 8], weight: 1.0, init_source_mm: [cen[0] + 1000.0 * ug[0], cen[1] + 1000.0 * ug[1], cen[2] + 1000.0 * ug[2]] });
        }
        let sol = solve(&geom, &obs, &cfg).expect("solve");
        let td = gauge.project_positions(&true_delta);
        let tq = gauge.project_delays(&true_delay);
        let mut worst_z: f64 = 0.0;
        for i in 0..8 {
            for k in 0..3 {
                let err = sol.mics[i].delta_mm[k] - td[i][k];
                assert!(err.abs() < 0.6, "mic {i} axis {k}: err {err} sigma {}", sol.mics[i].sigma_mm[k]);
                worst_z = worst_z.max(err.abs() / sol.mics[i].sigma_mm[k]);
            }
            let err = sol.mics[i].delay_us - tq[i];
            assert!(err.abs() < 2.0, "delay {i}: {err}");
        }
        assert!(worst_z < 4.5, "worst z {worst_z}");
        assert!(sol.sigma_us > 0.5 && sol.sigma_us < 1.3, "sigma {}", sol.sigma_us);
        let (mp, md, _) = predicted_precision(&geom, &sol.sources_mm, sol.sigma_us, &cfg).unwrap();
        assert!(mp > 0.0 && mp < 1.0 && md < 3.0);
    }
}
