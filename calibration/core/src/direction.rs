//! Per-call source direction with uncertainty.
//!
//! Likelihood of a source at centroid + R*u given the relative arrival times
//! (emission time profiled out), with per-channel variance = arrival variance
//! + model variance (calibration uncertainty). Evaluated on a 2 x 2 degree
//! azimuth/elevation grid over the upper hemisphere, marginalised over a set
//! of ranges 0.4..5 m with a uniform-solid-angle prior: that is the probability
//! map sent to the phone. The MAP cell is then refined by Gauss-Newton in the
//! local tangent plane (plus log-range and emission time), whose covariance
//! gives the error ellipse and cone. If the grid posterior is broad or
//! multimodal the cone is taken from the grid mass instead.
//!
//! Honest uncertainty: the per-channel variances are what the arrivals and
//! the model claim. If the arrivals do not fit one source that well
//! (chi^2/dof > 1 at the refined fit: a wrong peak, unmodelled acoustics, a
//! poor array model), the covariance is scaled by k = max(1, chi^2/dof) and
//! the grid likelihood tempered by 1/k, so the cone grows with the misfit
//! (x sqrt(k)) instead of staying tight around a wrong answer.

use crate::geometry::{angle_between_deg, az_el_of, dist, unit_from_az_el};
use crate::linalg::{inverse_spd, sym_eigen, Mat};
use crate::tdoa::Arrivals;
use pacal_proto::CHANNELS;
use serde::{Deserialize, Serialize};
use std::sync::OnceLock;

pub const GRID_STEP_DEG: f64 = 2.0;
pub const RANGES_MM: [f64; 9] = [400.0, 600.0, 800.0, 1000.0, 1300.0, 1700.0, 2200.0, 3000.0, 5000.0];

/// Array model used to interpret arrivals.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ArrayModel {
    pub pos_mm: [[f64; 3]; CHANNELS],
    pub delay_us: [f64; CHANNELS],
    pub c_mm_per_us: f64,
    /// Extra per-channel timing std from calibration uncertainty, us.
    pub model_sigma_us: f64,
    /// From a calibration solve (else the nominal CAD geometry).
    #[serde(default)]
    pub calibrated: bool,
}

impl ArrayModel {
    pub fn centroid(&self) -> [f64; 3] {
        let mut c = [0.0; 3];
        for p in &self.pos_mm {
            for k in 0..3 {
                c[k] += p[k] / CHANNELS as f64;
            }
        }
        c
    }
}

/// Direction grid over the whole sphere (rows from -90 to +90 deg; sources
/// below the array plane are legitimate when the array is tilted). The
/// phone's probability map covers the upper hemisphere: its elevation index
/// counts rows from the horizon (`row - n_el_below`).
pub struct HemiGrid {
    pub n_az: usize,
    /// Rows in total.
    pub n_el: usize,
    /// Rows below the horizon.
    pub n_el_below: usize,
    pub units: Vec<[f64; 3]>,
    pub omega: Vec<f64>,
}

impl HemiGrid {
    fn build() -> Self {
        let n_az = (360.0 / GRID_STEP_DEG) as usize;
        let n_el_below = (90.0 / GRID_STEP_DEG) as usize;
        let n_el = 2 * n_el_below;
        let mut units = Vec::with_capacity(n_az * n_el);
        let mut omega = Vec::with_capacity(n_az * n_el);
        let d = GRID_STEP_DEG.to_radians();
        for e in 0..n_el {
            let el = (e as f64 + 0.5) * GRID_STEP_DEG - 90.0;
            let (lo, hi) = ((el - 0.5 * GRID_STEP_DEG).to_radians(), (el + 0.5 * GRID_STEP_DEG).to_radians());
            let w = d * (hi.sin() - lo.sin());
            for a in 0..n_az {
                let az = (a as f64 + 0.5) * GRID_STEP_DEG;
                units.push(unit_from_az_el(az, el));
                omega.push(w);
            }
        }
        Self { n_az, n_el, n_el_below, units, omega }
    }
    pub fn get() -> &'static HemiGrid {
        static G: OnceLock<HemiGrid> = OnceLock::new();
        G.get_or_init(HemiGrid::build)
    }
    pub fn index(&self, az_i: usize, el_i: usize) -> usize {
        el_i * self.n_az + az_i
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Ellipse {
    /// 1-sigma semi-axes, degrees.
    pub major_deg: f64,
    pub minor_deg: f64,
    /// Orientation of the major axis, degrees from the local "increasing
    /// azimuth" direction toward "increasing elevation".
    pub angle_deg: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct DirectionEstimate {
    pub az_deg: f64,
    pub el_deg: f64,
    pub range_mm: f64,
    /// 68% interval of range (from the local fit), mm.
    pub range_lo_mm: f64,
    pub range_hi_mm: f64,
    pub cone68_deg: f64,
    pub cone95_deg: f64,
    pub ellipse: Ellipse,
    pub ambiguous: bool,
    /// Posterior mass more than ~10 deg (or 3 cones) away from the MAP.
    pub far_mass: f64,
    /// Sparse probability map: (az index, el index, level 1..255 log scale
    /// over 3 decades), on the GRID_STEP_DEG grid, upper hemisphere only (el
    /// index 0 = 0..2 deg).
    pub map: Vec<(u16, u8, u8)>,
    /// Weighted RMS of arrival residuals at the refined fit, us.
    pub residual_rms_us: f64,
    pub source_mm: [f64; 3],
    /// Emission time in the arrivals' time base, us.
    pub emission_us: f64,
    /// chi^2 per degree of freedom of the refined fit (expected noise =
    /// arrival variance + model variance).
    #[serde(default)]
    pub fit_chi2_dof: f64,
    /// Factor applied to the cones and ellipse for the misfit, sqrt(max(1, chi^2/dof)).
    #[serde(default = "one")]
    pub cone_scale: f64,
}

fn one() -> f64 {
    1.0
}

fn channel_weights(model: &ArrayModel, arr: &Arrivals) -> [f64; CHANNELS] {
    let mut w = [0.0; CHANNELS];
    for c in 0..CHANNELS {
        if arr.valid[c] {
            let s2 = arr.sigma_us[c].max(0.2).powi(2) + model.model_sigma_us.powi(2);
            w[c] = 1.0 / s2;
        }
    }
    w
}

/// Weighted residual cost with emission time profiled out; returns (cost, t).
fn profiled_cost(model: &ArrayModel, arr: &Arrivals, w: &[f64; CHANNELS], s: [f64; 3]) -> (f64, f64) {
    let mut e = [0.0; CHANNELS];
    let (mut sw, mut swe) = (0.0, 0.0);
    for c in 0..CHANNELS {
        if w[c] > 0.0 {
            e[c] = arr.a_us[c] - dist(s, model.pos_mm[c]) / model.c_mm_per_us - model.delay_us[c];
            sw += w[c];
            swe += w[c] * e[c];
        }
    }
    let t = swe / sw;
    let cost = (0..CHANNELS).filter(|&c| w[c] > 0.0).map(|c| w[c] * (e[c] - t).powi(2)).sum();
    (cost, t)
}

fn logsumexp(v: &[f64]) -> f64 {
    let m = v.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    if !m.is_finite() {
        return m;
    }
    m + v.iter().map(|x| (x - m).exp()).sum::<f64>().ln()
}

/// Tangent basis at unit vector u: e1 along increasing azimuth, e2 along increasing elevation.
fn tangent_basis(u: [f64; 3]) -> ([f64; 3], [f64; 3]) {
    let (az, el) = az_el_of(u);
    let (a, e) = (az.to_radians(), el.to_radians());
    let e1 = [-a.sin(), a.cos(), 0.0];
    let e2 = [-e.sin() * a.cos(), -e.sin() * a.sin(), e.cos()];
    (e1, e2)
}

fn normalize(v: [f64; 3]) -> [f64; 3] {
    let n = dist(v, [0.0; 3]);
    [v[0] / n, v[1] / n, v[2] / n]
}

pub fn estimate(model: &ArrayModel, arr: &Arrivals) -> DirectionEstimate {
    let grid = HemiGrid::get();
    let w = channel_weights(model, arr);
    let cen = model.centroid();
    let ncell = grid.units.len();
    let nr = RANGES_MM.len();
    let mut best_range = vec![0usize; ncell];
    let mut ll_all = vec![0.0; ncell * nr];
    for (i, u) in grid.units.iter().enumerate() {
        let ll = &mut ll_all[i * nr..(i + 1) * nr];
        for (r, &rng) in RANGES_MM.iter().enumerate() {
            let s = [cen[0] + rng * u[0], cen[1] + rng * u[1], cen[2] + rng * u[2]];
            ll[r] = -0.5 * profiled_cost(model, arr, &w, s).0;
        }
        best_range[i] = (0..nr).max_by(|&a, &b| ll[a].partial_cmp(&ll[b]).unwrap()).unwrap();
    }
    // Grid posterior with the likelihood tempered by 1/k.
    let posterior = |k: f64| -> Vec<f64> {
        let mut tmp = vec![0.0; nr];
        let logp: Vec<f64> = (0..ncell)
            .map(|i| {
                for r in 0..nr {
                    tmp[r] = ll_all[i * nr + r] / k;
                }
                logsumexp(&tmp) - (nr as f64).ln() + grid.omega[i].ln()
            })
            .collect();
        let z = logsumexp(&logp);
        logp.iter().map(|l| (l - z).exp()).collect()
    };
    let mut p = posterior(1.0);
    let imap = (0..ncell).max_by(|&a, &b| p[a].partial_cmp(&p[b]).unwrap()).unwrap();

    // Local refinement in (alpha, beta, ln R) with the emission time profiled
    // out (t enters linearly; eliminating it removes the range/time valley).
    let mut u = grid.units[imap];
    let mut ln_r = RANGES_MM[best_range[imap]].ln();
    let prior_ln_r = (1000.0f64).ln();
    let prior_sd = 1.5;
    let sw: f64 = w.iter().sum();
    let resid = |u: [f64; 3], ln_r: f64| -> (Vec<f64>, f64) {
        let r = ln_r.exp();
        let s = [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]];
        let mut e = [0.0; CHANNELS];
        let mut swe = 0.0;
        for c in 0..CHANNELS {
            if w[c] > 0.0 {
                e[c] = arr.a_us[c] - dist(s, model.pos_mm[c]) / model.c_mm_per_us - model.delay_us[c];
                swe += w[c] * e[c];
            }
        }
        let t = swe / sw;
        let mut v = Vec::with_capacity(CHANNELS + 1);
        for c in 0..CHANNELS {
            if w[c] > 0.0 {
                v.push((e[c] - t) * w[c].sqrt());
            }
        }
        v.push((ln_r - prior_ln_r) / prior_sd);
        (v, t)
    };
    let mut cov3 = Mat::identity(3);
    for _ in 0..30 {
        let (e1, e2) = tangent_basis(u);
        let at = |th: &[f64; 3]| -> Vec<f64> {
            let uu = normalize([
                u[0] + th[0] * e1[0] + th[1] * e2[0],
                u[1] + th[0] * e1[1] + th[1] * e2[1],
                u[2] + th[0] * e1[2] + th[1] * e2[2],
            ]);
            resid(uu, ln_r + th[2]).0
        };
        let r0 = at(&[0.0; 3]);
        let steps = [1e-6, 1e-6, 1e-5];
        let mut jac = Mat::zeros(r0.len(), 3);
        for k in 0..3 {
            let mut th = [0.0; 3];
            th[k] = steps[k];
            let rp = at(&th);
            th[k] = -steps[k];
            let rm = at(&th);
            for i in 0..r0.len() {
                jac[(i, k)] = (rp[i] - rm[i]) / (2.0 * steps[k]);
            }
        }
        let jt = jac.transpose();
        let mut h = jt.mul(&jac);
        for k in 0..3 {
            h[(k, k)] += 1e-12;
        }
        let g = jt.mul_vec(&r0);
        let Some(hinv) = inverse_spd(&h) else { break };
        cov3 = hinv.clone();
        let step: Vec<f64> = hinv.mul_vec(&g).iter().map(|x| -x).collect();
        let step = [step[0].clamp(-0.1, 0.1), step[1].clamp(-0.1, 0.1), step[2].clamp(-1.0, 1.0)];
        let c0: f64 = r0.iter().map(|x| x * x).sum();
        let mut scale = 1.0;
        let mut accepted = false;
        for _ in 0..8 {
            let th = [step[0] * scale, step[1] * scale, step[2] * scale];
            let c1: f64 = at(&th).iter().map(|x| x * x).sum();
            if c1 <= c0 {
                u = normalize([
                    u[0] + th[0] * e1[0] + th[1] * e2[0],
                    u[1] + th[0] * e1[1] + th[1] * e2[1],
                    u[2] + th[0] * e1[2] + th[1] * e2[2],
                ]);
                ln_r += th[2];
                accepted = true;
                break;
            }
            scale *= 0.5;
        }
        if !accepted || (step[0].abs() + step[1].abs()) < 1e-10 {
            break;
        }
    }
    let (rfin, t) = resid(u, ln_r);
    let nres = rfin.len() - 1;
    let chi2: f64 = rfin[..nres].iter().map(|x| x * x).sum();
    let wrms = (chi2 / sw).sqrt();
    // Misfit scale: 4 parameters (direction, range, emission time).
    let dof = nres.saturating_sub(4).max(1) as f64;
    let chi2_dof = chi2 / dof;
    let k = chi2_dof.max(1.0);
    if k > 1.0 {
        p = posterior(k);
    }
    let mut cov4 = cov3;
    for i in 0..3 {
        for j in 0..3 {
            cov4[(i, j)] *= k;
        }
    }
    // Tangent-plane covariance (radians^2) -> ellipse.
    let mut c2 = Mat::zeros(2, 2);
    for i in 0..2 {
        for j in 0..2 {
            c2[(i, j)] = cov4[(i, j)];
        }
    }
    let (ev, evec) = sym_eigen(&c2);
    let major = ev[1].max(0.0).sqrt().to_degrees();
    let minor = ev[0].max(0.0).sqrt().to_degrees();
    let angle = evec[(1, 1)].atan2(evec[(0, 1)]).to_degrees();
    let sd_ln_r = cov4[(2, 2)].max(0.0).sqrt();

    // Grid mass around the refined direction.
    let mut by_angle: Vec<(f64, f64)> = (0..ncell).filter(|&i| p[i] > 1e-12).map(|i| (angle_between_deg(grid.units[i], u), p[i])).collect();
    by_angle.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
    let total: f64 = by_angle.iter().map(|x| x.1).sum::<f64>().max(1e-300);
    let mut cum = 0.0;
    let (mut g68, mut g95) = (None, None);
    let mut near_mass = 0.0;
    for &(ang, m) in &by_angle {
        cum += m / total;
        if ang <= 1.5 * GRID_STEP_DEG {
            near_mass += m / total;
        }
        if g68.is_none() && cum >= 0.68 {
            g68 = Some(ang);
        }
        if g95.is_none() && cum >= 0.95 {
            g95 = Some(ang);
        }
    }
    let (mut cone68, mut cone95) = (1.515 * major, 2.448 * major);
    if near_mass < 0.9 {
        cone68 = cone68.max(g68.unwrap_or(90.0));
        cone95 = cone95.max(g95.unwrap_or(90.0));
    }
    cone68 = cone68.min(180.0);
    cone95 = cone95.min(180.0);
    let far_radius = (3.0 * cone95).max(10.0);
    let far_mass = by_angle.iter().filter(|x| x.0 > far_radius).map(|x| x.1).sum::<f64>() / total;

    // Sparse map.
    let pmax = p.iter().cloned().fold(0.0, f64::max).max(1e-300);
    let first_up = grid.n_el_below * grid.n_az;
    let mut cells: Vec<(usize, f64)> = (first_up..ncell).filter(|&i| p[i] >= 1e-3 * pmax).map(|i| (i, p[i])).collect();
    cells.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap());
    cells.truncate(400);
    let map = cells
        .iter()
        .map(|&(i, v)| {
            let level = (255.0 * (1.0 + (v / pmax).log10() / 3.0)).round().clamp(1.0, 255.0) as u8;
            ((i % grid.n_az) as u16, (i / grid.n_az - grid.n_el_below) as u8, level)
        })
        .collect();

    let (az, el) = az_el_of(u);
    let r = ln_r.exp();
    DirectionEstimate {
        az_deg: az,
        el_deg: el,
        range_mm: r,
        range_lo_mm: (ln_r - sd_ln_r).exp(),
        range_hi_mm: (ln_r + sd_ln_r).exp(),
        cone68_deg: cone68,
        cone95_deg: cone95,
        ellipse: Ellipse { major_deg: major, minor_deg: minor, angle_deg: angle },
        ambiguous: far_mass > 0.05,
        far_mass,
        map,
        residual_rms_us: wrms,
        source_mm: [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]],
        emission_us: t,
        fit_chi2_dof: chi2_dof,
        cone_scale: k.sqrt(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::geometry::{sound_speed_mm_per_us, Geometry};

    fn model() -> ArrayModel {
        let g = Geometry::nominal();
        let mut pos = [[0.0; 3]; CHANNELS];
        for (i, m) in g.mics.iter().enumerate() {
            pos[i] = m.pos_mm;
        }
        ArrayModel { pos_mm: pos, delay_us: [0.0; CHANNELS], c_mm_per_us: sound_speed_mm_per_us(20.0), model_sigma_us: 0.5, calibrated: true }
    }

    fn arrivals_for(m: &ArrayModel, s: [f64; 3], noise: &[f64]) -> Arrivals {
        let mut a = [0.0; CHANNELS];
        for c in 0..CHANNELS {
            a[c] = dist(s, m.pos_mm[c]) / m.c_mm_per_us + noise[c % noise.len()];
        }
        let mean = a.iter().sum::<f64>() / 8.0;
        a.iter_mut().for_each(|x| *x -= mean);
        Arrivals {
            a_us: a,
            valid: [true; CHANNELS],
            pair_sigma_us: 1.0,
            sigma_us: [0.7; CHANNELS],
            inlier_pairs: 28,
            mean_coherence: 0.9,
            gating_shift_us: 0.0,
            ..Default::default()
        }
    }

    #[test]
    fn recovers_direction_and_cone() {
        let m = model();
        let cen = m.centroid();
        for &(az, el, r) in &[(30.0, 20.0, 800.0), (200.0, 55.0, 1500.0), (300.0, 80.0, 600.0), (95.0, 8.0, 2000.0), (140.0, -35.0, 900.0), (250.0, -70.0, 1200.0)] {
            let u = unit_from_az_el(az, el);
            let s = [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]];
            let est = estimate(&m, &arrivals_for(&m, s, &[0.0]));
            let err = angle_between_deg(unit_from_az_el(est.az_deg, est.el_deg), u);
            assert!(err < 0.05, "az {az} el {el}: err {err}");
            assert!(est.cone68_deg > 0.0 && est.cone68_deg < 3.0, "cone {}", est.cone68_deg);
            assert!(!est.ambiguous);
        }
    }

    #[test]
    fn cone_covers_noisy_truth() {
        // With noise matching the stated sigma, the 95% cone should contain the
        // truth in most trials.
        let m = model();
        let cen = m.centroid();
        let mut inside = 0;
        let trials = 60;
        let mut seed = 12345u64;
        for k in 0..trials {
            let az = (k as f64 * 37.0) % 360.0;
            let el = 10.0 + (k as f64 * 13.0) % 75.0;
            let u = unit_from_az_el(az, el);
            let s = [cen[0] + 1000.0 * u[0], cen[1] + 1000.0 * u[1], cen[2] + 1000.0 * u[2]];
            let noise: Vec<f64> = (0..8)
                .map(|_| {
                    seed ^= seed << 13;
                    seed ^= seed >> 7;
                    seed ^= seed << 17;
                    let u1 = (seed >> 11) as f64 / (1u64 << 53) as f64 + 1e-12;
                    seed ^= seed << 13;
                    seed ^= seed >> 7;
                    seed ^= seed << 17;
                    let u2 = (seed >> 11) as f64 / (1u64 << 53) as f64;
                    0.86 * (-2.0 * u1.ln()).sqrt() * (6.283185307 * u2).cos()
                })
                .collect();
            let est = estimate(&m, &arrivals_for(&m, s, &noise));
            let err = angle_between_deg(unit_from_az_el(est.az_deg, est.el_deg), u);
            if err <= est.cone95_deg {
                inside += 1;
            }
        }
        assert!(inside as f64 >= 0.85 * trials as f64, "{inside}/{trials}");
    }
}
