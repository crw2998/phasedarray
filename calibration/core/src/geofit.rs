//! Point-source fits of one call's arrival times against the current array
//! model, used to validate arrival picks (see [`crate::tdoa`]).
//!
//! Model (mm, us): `a_c = t + |s - m_c| / c + d_c + e_c`, with the source `s`
//! and emission time `t` free, the array (`m_c`, `d_c`) from the model. A weak
//! log-range prior (1 m, x/e^1.5, as in the solver) keeps far sources well
//! conditioned.
//!
//! [`robust_fit`] finds the source that most channels agree with: a grid
//! search over all directions (sources below the array plane are real when
//! the array is tilted, and a reflection's image source is representable)
//! and ranges with a truncated
//! quadratic cost and the emission time from the median, then Gauss-Newton on
//! the agreeing channels, iterated until the inlier set is stable. Wrong peaks
//! on a minority of channels (echoes, correlation side lobes one carrier cycle
//! off) do not move the result.

use crate::direction::ArrayModel;
use crate::geometry::{az_el_of, dist, unit_from_az_el};
use crate::linalg::{solve_spd, Mat};
use pacal_proto::CHANNELS;
use std::sync::OnceLock;

const RANGE_PRIOR_MM: f64 = 1000.0;
const RANGE_PRIOR_LN_SD: f64 = 1.5;
/// Candidate ranges of the grid search, mm.
const GRID_RANGES_MM: [f64; 5] = [400.0, 700.0, 1200.0, 2200.0, 5000.0];
const GRID_STEP_DEG: f64 = 4.0;
const GRID_MIN_EL_DEG: f64 = -90.0;

#[derive(Clone, Debug)]
pub struct SourceFit {
    pub source_mm: [f64; 3],
    pub emission_us: f64,
    /// a_c - predicted arrival for every channel with an arrival (also the
    /// ones not used in the fit), us.
    pub resid_us: [f64; CHANNELS],
    pub used: [bool; CHANNELS],
    /// Sum over used channels of (resid / sigma)^2.
    pub chi2: f64,
    /// Used channels minus the 4 source parameters (>= 0).
    pub dof: usize,
}

impl SourceFit {
    pub fn az_el(&self, model: &ArrayModel) -> (f64, f64) {
        let c = model.centroid();
        az_el_of([self.source_mm[0] - c[0], self.source_mm[1] - c[1], self.source_mm[2] - c[2]])
    }
    pub fn rms_us(&self) -> f64 {
        let v: Vec<f64> = (0..CHANNELS).filter(|&c| self.used[c]).map(|c| self.resid_us[c]).collect();
        (v.iter().map(|r| r * r).sum::<f64>() / v.len().max(1) as f64).sqrt()
    }
    /// chi^2 per degree of freedom (1 when there are no spare channels).
    pub fn chi2_dof(&self) -> f64 {
        if self.dof == 0 {
            1.0
        } else {
            self.chi2 / self.dof as f64
        }
    }
}

fn grid() -> &'static Vec<[f64; 3]> {
    static G: OnceLock<Vec<[f64; 3]>> = OnceLock::new();
    G.get_or_init(|| {
        let mut v = Vec::new();
        let mut el = GRID_MIN_EL_DEG + 0.5 * GRID_STEP_DEG;
        while el < 90.0 {
            let n = ((360.0 * el.to_radians().cos() / GRID_STEP_DEG).round() as usize).max(1);
            for i in 0..n {
                v.push(unit_from_az_el(360.0 * i as f64 / n as f64, el));
            }
            el += GRID_STEP_DEG;
        }
        v
    })
}

fn predicted(model: &ArrayModel, s: [f64; 3], c: usize) -> f64 {
    dist(s, model.pos_mm[c]) / model.c_mm_per_us + model.delay_us[c]
}

/// Weighted Gauss-Newton (Levenberg-Marquardt) fit of source and emission
/// time on the `used` channels, weights 1/`sig2`, from `init` (mm).
pub fn fit_source(model: &ArrayModel, a: &[f64; CHANNELS], sig2: &[f64; CHANNELS], used: &[bool; CHANNELS], init: [f64; 3]) -> SourceFit {
    let cen = model.centroid();
    let c = model.c_mm_per_us;
    let w: Vec<f64> = (0..CHANNELS).map(|i| if used[i] { 1.0 / sig2[i].max(1e-6) } else { 0.0 }).collect();
    let sw: f64 = w.iter().sum::<f64>().max(1e-12);
    let mut s = init;
    let t_of = |s: [f64; 3]| (0..CHANNELS).map(|i| w[i] * (a[i] - predicted(model, s, i))).sum::<f64>() / sw;
    let mut t = t_of(s);
    let prior = |s: [f64; 3]| -> (f64, [f64; 3]) {
        let v = [s[0] - cen[0], s[1] - cen[1], s[2] - cen[2]];
        let r2 = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).max(1.0);
        let res = (0.5 * r2.ln() - RANGE_PRIOR_MM.ln()) / RANGE_PRIOR_LN_SD;
        (res, [v[0] / (r2 * RANGE_PRIOR_LN_SD), v[1] / (r2 * RANGE_PRIOR_LN_SD), v[2] / (r2 * RANGE_PRIOR_LN_SD)])
    };
    let cost = |s: [f64; 3], t: f64| -> f64 {
        let mut k = 0.5 * prior(s).0.powi(2);
        for i in 0..CHANNELS {
            if used[i] {
                k += 0.5 * w[i] * (a[i] - t - predicted(model, s, i)).powi(2);
            }
        }
        k
    };
    let mut lambda = 1e-3;
    let mut cur = cost(s, t);
    for _ in 0..40 {
        let mut h = Mat::zeros(4, 4);
        let mut g = [0.0; 4];
        for i in 0..CHANNELS {
            if !used[i] {
                continue;
            }
            let rr = dist(s, model.pos_mm[i]).max(1e-9);
            let r = a[i] - t - rr / c - model.delay_us[i];
            let j = [-(s[0] - model.pos_mm[i][0]) / rr / c, -(s[1] - model.pos_mm[i][1]) / rr / c, -(s[2] - model.pos_mm[i][2]) / rr / c, -1.0];
            for p in 0..4 {
                g[p] += w[i] * j[p] * r;
                for q in 0..4 {
                    h[(p, q)] += w[i] * j[p] * j[q];
                }
            }
        }
        let (pr, pg) = prior(s);
        for p in 0..3 {
            g[p] += pg[p] * pr;
            for q in 0..3 {
                h[(p, q)] += pg[p] * pg[q];
            }
        }
        let mut accepted = false;
        for _ in 0..10 {
            let mut hd = h.clone();
            for p in 0..4 {
                hd[(p, p)] += lambda * h[(p, p)].max(1e-9) + 1e-12;
            }
            let Some(step) = solve_spd(&hd, &g.iter().map(|v| -v).collect::<Vec<_>>()) else {
                lambda *= 10.0;
                continue;
            };
            // Keep steps physical (at most 0.5 m per iteration).
            let n = (step[0] * step[0] + step[1] * step[1] + step[2] * step[2]).sqrt();
            let k = if n > 500.0 { 500.0 / n } else { 1.0 };
            let s1 = [s[0] + k * step[0], s[1] + k * step[1], s[2] + k * step[2]];
            let t1 = t + k * step[3];
            let c1 = cost(s1, t1);
            if c1.is_finite() && c1 <= cur {
                let small = n * k < 1e-3 && (k * step[3]).abs() < 1e-4;
                s = s1;
                t = t1;
                cur = c1;
                lambda = (lambda / 3.0).max(1e-9);
                accepted = true;
                if small {
                    lambda = -1.0;
                }
                break;
            }
            lambda *= 4.0;
        }
        if !accepted || lambda < 0.0 {
            break;
        }
    }
    let mut resid = [0.0; CHANNELS];
    let mut chi2 = 0.0;
    let mut n = 0usize;
    for i in 0..CHANNELS {
        resid[i] = a[i] - t - predicted(model, s, i);
        if used[i] {
            chi2 += w[i] * resid[i] * resid[i];
            n += 1;
        }
    }
    SourceFit { source_mm: s, emission_us: t, resid_us: resid, used: *used, chi2, dof: n.saturating_sub(4) }
}

fn median(mut v: Vec<f64>) -> f64 {
    if v.is_empty() {
        return 0.0;
    }
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let n = v.len();
    if n % 2 == 1 {
        v[n / 2]
    } else {
        0.5 * (v[n / 2 - 1] + v[n / 2])
    }
}

/// One set of arrival times for the grid search of [`robust_fit`] and
/// [`anchored_fit`]: times (us, own time base), the channels to use and each
/// channel's inlier threshold (us).
struct ArrivalSet<'a> {
    a: &'a [f64; CHANNELS],
    cand: &'a [bool; CHANNELS],
    thr: &'a [f64; CHANNELS],
}

/// The grid point (all directions x `GRID_RANGES_MM`) that most channels of
/// all `sets` agree with: truncated quadratic cost, each set with its own
/// emission time (the median); ties broken by the untruncated cost.
fn grid_search(model: &ArrayModel, sets: &[ArrivalSet]) -> Option<[f64; 3]> {
    let cen = model.centroid();
    let mut best: Option<(f64, f64, [f64; 3])> = None;
    let idx: Vec<Vec<usize>> = sets.iter().map(|set| (0..CHANNELS).filter(|&c| set.cand[c]).collect()).collect();
    let mut e: Vec<Vec<f64>> = idx.iter().map(|i| vec![0.0; i.len()]).collect();
    for u in grid() {
        for &r in &GRID_RANGES_MM {
            let s = [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]];
            let (mut cost, mut ss) = (0.0, 0.0);
            for (j, set) in sets.iter().enumerate() {
                for (k, &c) in idx[j].iter().enumerate() {
                    e[j][k] = set.a[c] - predicted(model, s, c);
                }
                let t = median(e[j].clone());
                for (k, &c) in idx[j].iter().enumerate() {
                    let z = ((e[j][k] - t) / set.thr[c]).powi(2);
                    cost += z.min(1.0);
                    ss += z;
                }
            }
            if best.map_or(true, |b| (cost, ss) < (b.0, b.1)) {
                best = Some((cost, ss, s));
            }
        }
    }
    best.map(|b| b.2)
}

/// From the grid point `s0`: the channels within `thr` of it (emission time
/// from the median), then Gauss-Newton on those, iterated until the inlier
/// set is stable. `None` if fewer than 4 channels agree.
fn refine_inliers(model: &ArrayModel, a: &[f64; CHANNELS], sig2: &[f64; CHANNELS], cand: &[bool; CHANNELS], thr: &[f64; CHANNELS], s0: [f64; 3]) -> Option<SourceFit> {
    let idx: Vec<usize> = (0..CHANNELS).filter(|&c| cand[c]).collect();
    // Initial inliers at the best grid point.
    let t0 = median(idx.iter().map(|&c| a[c] - predicted(model, s0, c)).collect());
    let mut inl = [false; CHANNELS];
    for &c in &idx {
        inl[c] = (a[c] - t0 - predicted(model, s0, c)).abs() < thr[c];
    }
    let mut fit = None;
    let mut init = s0;
    for _ in 0..6 {
        if inl.iter().filter(|&&v| v).count() < 4 {
            return None;
        }
        let f = fit_source(model, a, sig2, &inl, init);
        let mut next = [false; CHANNELS];
        for &c in &idx {
            next[c] = f.resid_us[c].abs() < thr[c];
        }
        init = f.source_mm;
        let stable = next == inl;
        fit = Some(f);
        if stable {
            break;
        }
        inl = next;
    }
    let f = fit?;
    (f.used.iter().filter(|&&v| v).count() >= 4).then_some(f)
}

/// Robust source fit: the source most of the `cand` channels agree with to
/// within `thr` (us, per channel). Returns the fit on the agreeing channels
/// (`used` = inliers) or `None` if fewer than 4 channels agree.
pub fn robust_fit(model: &ArrayModel, a: &[f64; CHANNELS], sig2: &[f64; CHANNELS], cand: &[bool; CHANNELS], thr: &[f64; CHANNELS]) -> Option<SourceFit> {
    if cand.iter().filter(|&&c| c).count() < 4 {
        return None;
    }
    let s0 = grid_search(model, &[ArrivalSet { a, cand, thr }])?;
    refine_inliers(model, a, sig2, cand, thr, s0)
}

/// [`robust_fit`] of the arrivals `a` whose basin is chosen jointly with a
/// second set of arrival times of the same call that cannot slip a carrier
/// cycle (`anchor`, own time base, e.g. matched-filter envelope peaks; coarser,
/// so a wider `anchor_thr`): any four picks fit *some* source exactly, so
/// four mutually consistent wrong picks can win a pick-only grid search; the
/// anchor rules such basins out. The fit itself uses the picks only.
/// Without at least 4 anchor channels this is [`robust_fit`].
#[allow(clippy::too_many_arguments)]
pub fn anchored_fit(
    model: &ArrayModel,
    a: &[f64; CHANNELS],
    sig2: &[f64; CHANNELS],
    cand: &[bool; CHANNELS],
    thr: &[f64; CHANNELS],
    anchor: &[f64; CHANNELS],
    anchor_cand: &[bool; CHANNELS],
    anchor_thr: &[f64; CHANNELS],
) -> Option<SourceFit> {
    if anchor_cand.iter().filter(|&&c| c).count() < 4 {
        return robust_fit(model, a, sig2, cand, thr);
    }
    if cand.iter().filter(|&&c| c).count() < 4 {
        return None;
    }
    let s0 = grid_search(model, &[ArrivalSet { a, cand, thr }, ArrivalSet { a: anchor, cand: anchor_cand, thr: anchor_thr }])?;
    refine_inliers(model, a, sig2, cand, thr, s0)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::geometry::{sound_speed_mm_per_us, Geometry};

    fn model() -> ArrayModel {
        let g = Geometry::nominal();
        ArrayModel { pos_mm: std::array::from_fn(|i| g.mics[i].pos_mm), delay_us: [0.0; CHANNELS], c_mm_per_us: sound_speed_mm_per_us(20.0), model_sigma_us: 1.0, calibrated: true }
    }

    #[test]
    fn robust_fit_ignores_wrong_peaks() {
        let m = model();
        let cen = m.centroid();
        for &(az, el, r, ref bad) in &[(30.0, 20.0, 800.0, vec![(2usize, 167.0)]), (200.0, 60.0, 1500.0, vec![(0, -140.0), (5, 310.0)]), (300.0, 5.0, 600.0, vec![(1, 90.0), (4, -170.0), (7, 450.0)])] {
            let u = unit_from_az_el(az, el);
            let s = [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]];
            let mut a = [0.0; CHANNELS];
            for c in 0..CHANNELS {
                a[c] = 500.0 + predicted(&m, s, c) + 0.3 * ((c * 7 % 5) as f64 - 2.0);
            }
            for &(c, d) in bad {
                a[c] += d;
            }
            let f = robust_fit(&m, &a, &[1.0; CHANNELS], &[true; CHANNELS], &[15.0; CHANNELS]).expect("fit");
            for c in 0..CHANNELS {
                let is_bad = bad.iter().any(|b| b.0 == c);
                assert_eq!(f.used[c], !is_bad, "az {az} el {el}: channel {c} resid {}", f.resid_us[c]);
                if is_bad {
                    let d = bad.iter().find(|b| b.0 == c).unwrap().1;
                    assert!((f.resid_us[c] - d).abs() < 3.0, "resid {} vs {d}", f.resid_us[c]);
                }
            }
            let (faz, fel) = f.az_el(&m);
            let err = crate::geometry::angle_between_deg(unit_from_az_el(faz, fel), u);
            assert!(err < 0.5, "direction error {err}");
            assert!(f.chi2_dof() < 2.0);
        }
    }
    /// Three wrong picks and one right one fit a wrong source exactly (any
    /// four picks fit some source): the picks alone can settle in that basin
    /// (in these cases they do); anchored on envelope-like times of the
    /// right source (biased by up to 8 us), the fit uses the five right picks.
    #[test]
    fn anchored_fit_takes_the_anchors_basin() {
        let m = model();
        let cen = m.centroid();
        let at = |az: f64, el: f64, r: f64| {
            let u = unit_from_az_el(az, el);
            [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]]
        };
        let wrong = [1usize, 2, 3];
        for &((az, el), (waz, wel)) in &[((300.0, 60.0), (90.0, 30.0)), ((300.0, 60.0), (340.0, 80.0)), ((80.0, 75.0), (350.0, 5.0))] {
            let (s, sw) = (at(az, el, 1000.0), at(waz, wel, 900.0));
            // Channel 0 is right and consistent with the wrong source too.
            let tw = 500.0 + predicted(&m, s, 0) - predicted(&m, sw, 0);
            let mut a = [0.0; CHANNELS];
            let mut env = [0.0; CHANNELS];
            for c in 0..CHANNELS {
                a[c] = if wrong.contains(&c) { tw + predicted(&m, sw, c) } else { 500.0 + predicted(&m, s, c) };
                env[c] = 80.0 + predicted(&m, s, c) + 8.0 * ((c * 5 % 7) as f64 / 3.0 - 1.0);
            }
            let (all, thr) = ([true; CHANNELS], [15.0; CHANNELS]);
            let err = |f: &SourceFit| {
                let (faz, fel) = f.az_el(&m);
                crate::geometry::angle_between_deg(unit_from_az_el(faz, fel), unit_from_az_el(az, el))
            };
            let plain = robust_fit(&m, &a, &[1.0; CHANNELS], &all, &thr).expect("fit");
            let f = anchored_fit(&m, &a, &[1.0; CHANNELS], &all, &thr, &env, &all, &[45.0; CHANNELS]).expect("fit");
            eprintln!("az {az} el {el}: picks alone {:.1} deg off, anchored {:.2} deg", err(&plain), err(&f));
            assert!(err(&f) < 0.5, "az {az} el {el}: anchored fit {:.1} deg off", err(&f));
            for c in 0..CHANNELS {
                assert_eq!(f.used[c], !wrong.contains(&c), "az {az} el {el}: channel {c} resid {}", f.resid_us[c]);
            }
            // Fewer than 4 anchor channels: the plain robust fit.
            let few: [bool; CHANNELS] = std::array::from_fn(|c| c < 3);
            let g = anchored_fit(&m, &a, &[1.0; CHANNELS], &all, &thr, &env, &few, &[45.0; CHANNELS]).expect("fit");
            assert_eq!(g.source_mm, plain.source_mm);
        }
    }
}

