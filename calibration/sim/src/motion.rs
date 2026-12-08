//! The Returns mode's motion analysis in simulation: a source moving along a
//! great circle around the array at a constant angular rate
//! ([`crate::synth::render_moving`]: per-sample retarded position, so each
//! channel gets a time-varying delay), through the firmware decimator, the
//! server's per-call processing (`session::process_call`, nominal array
//! model, the true array perturbed) and `pacal_core::motion::estimate`;
//! compared with the true displacement between the two segments' timing
//! centres.

use crate::synth::{mix, render_moving, Rng, Room, Scene, Truth, FS48};
use pacal_core::geometry::{az_el_of, dist, sound_speed_mm_per_us, unit_from_az_el, Gauge};
use pacal_core::motion::{self, MotionConfig, MotionEstimate};
use pacal_core::session;
use pacal_core::signals::CallSpec;
use pacal_proto::halfband::Decimator;
use pacal_proto::CHANNELS;
use rustfft::FftPlanner;
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MotionTrialConfig {
    pub call: CallSpec,
    pub fraction: f64,
    /// Angular rate along the great circle, deg/s.
    pub rate_deg_s: f64,
    pub range_mm: f64,
    pub noise_lsb: f64,
    pub level_lsb_at_1m: f64,
    pub room: Room,
    pub dispersion_us_per_khz: Vec<f64>,
    /// True array = nominal perturbed by these (the model stays nominal).
    pub pos_sigma_mm: f64,
    pub delay_sigma_us: f64,
    /// Direction at mid-call (random over el 10..80 deg if None) and the
    /// travel direction in the tangent plane, deg from increasing azimuth
    /// toward increasing elevation (random if None).
    pub dir: Option<(f64, f64)>,
    pub travel_deg: Option<f64>,
    pub seed: u64,
}

impl Default for MotionTrialConfig {
    fn default() -> Self {
        Self {
            call: CallSpec::preset("motion90").unwrap(),
            fraction: motion::DEFAULT_FRACTION,
            rate_deg_s: 0.0,
            range_mm: 1000.0,
            noise_lsb: 4.0,
            level_lsb_at_1m: 150.0,
            room: Room { table_z_mm: None, wall_x_mm: None, ..Room::default() },
            dispersion_us_per_khz: Vec::new(),
            pos_sigma_mm: 0.5,
            delay_sigma_us: 1.0,
            dir: None,
            travel_deg: None,
            seed: 1,
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct MotionTrial {
    pub az_deg: f64,
    pub el_deg: f64,
    pub travel_deg: f64,
    pub rate_deg_s: f64,
    /// True displacement between the segments' timing centres, in the
    /// estimate's tangent-plane coordinates, deg.
    pub truth_d_deg: [f64; 2],
    pub accepted: bool,
    pub est: Option<MotionEstimate>,
    pub error: Option<String>,
    /// Compute time of the motion estimate alone, ms.
    pub ms: f64,
}

fn tangent_basis(u: [f64; 3]) -> ([f64; 3], [f64; 3]) {
    let (az, el) = az_el_of(u);
    let (a, e) = (az.to_radians(), el.to_radians());
    ([-a.sin(), a.cos(), 0.0], [-e.sin() * a.cos(), -e.sin() * a.sin(), e.cos()])
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

/// One trial (see the module doc).
pub fn run_motion_trial(cfg: &MotionTrialConfig, planner: &mut FftPlanner<f64>) -> MotionTrial {
    let mut rng = Rng(cfg.seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1);
    rng.next_u64();
    let mut truth = Truth::random(&mut rng, cfg.pos_sigma_mm, cfg.delay_sigma_us, 0.5);
    let probe = Scene::new(Truth::zero());
    let gauge = Gauge::new(&probe.geom);
    truth.delta_mm = gauge.project_positions(&truth.delta_mm);
    let mut scene = Scene::new(truth);
    scene.noise_lsb = cfg.noise_lsb;
    scene.level_lsb_at_1m = cfg.level_lsb_at_1m;
    scene.room = cfg.room.clone();
    scene.dispersion_us_per_khz = cfg.dispersion_us_per_khz.clone();
    let (az, el) = cfg.dir.unwrap_or_else(|| (360.0 * rng.u(), 10.0 + 70.0 * rng.u()));
    let beta = cfg.travel_deg.unwrap_or_else(|| 360.0 * rng.u());
    let cen = scene.geom.centroid();
    let u0 = unit_from_az_el(az, el);
    let (e1, e2) = tangent_basis(u0);
    let b = beta.to_radians();
    let wdir = [b.cos() * e1[0] + b.sin() * e2[0], b.cos() * e1[1] + b.sin() * e2[1], b.cos() * e1[2] + b.sin() * e2[2]];
    let dur = cfg.call.duration();
    let omega = cfg.rate_deg_s.to_radians();
    let r = cfg.range_mm;
    let dir_at = move |t: f64| -> [f64; 3] {
        let p = omega * (t - 0.5 * dur);
        [p.cos() * u0[0] + p.sin() * wdir[0], p.cos() * u0[1] + p.sin() * wdir[1], p.cos() * u0[2] + p.sin() * wdir[2]]
    };
    let path = move |t: f64| -> [f64; 3] {
        let u = dir_at(t);
        [cen[0] + r * u[0], cen[1] + r * u[1], cen[2] + r * u[2]]
    };
    // A window as the server cuts it around a reported emission time (+-60 ms error).
    let emit = 20_000.0 + 1000.0 * rng.u();
    let reported_us = (emit + 0.06 * FS48 * (2.0 * rng.u() - 1.0)) / FS48 * 1e6;
    let (t0, t1) = session::search_window_us(reported_us, &cfg.call, false);
    let w0 = (t0 * 1e-6 * FS48).floor() as i64;
    let wlen = ((t1 - t0) * 1e-6 * FS48) as usize;
    let rendered = render_moving(planner, &scene, &cfg.call, &path, emit);
    let raw = mix(w0 - 300, wlen + 300, &[&rendered], scene.noise_lsb, &mut rng);
    let mut d = Decimator::new();
    let mut out = Vec::new();
    d.process(&raw, &mut out);
    let skip = 150;
    let frames = out.len() / CHANNELS - skip;
    let chans: Vec<Vec<f64>> = (0..CHANNELS).map(|ch| (0..frames).map(|f| out[(f + skip) * CHANNELS + ch] as f64).collect()).collect();
    let c = sound_speed_mm_per_us(scene.temp_c);
    let model = session::array_model(&scene.geom, c, None);
    let mut trial = MotionTrial { az_deg: az, el_deg: el, travel_deg: beta, rate_deg_s: cfg.rate_deg_s, truth_d_deg: [0.0; 2], accepted: false, est: None, error: None, ms: 0.0 };
    let Some(o) = session::process_call(planner, &chans, 0.0, 24_000.0, &cfg.call, &model, None, false) else {
        trial.error = Some("window too short".into());
        return trial;
    };
    trial.accepted = o.ok;
    let t = std::time::Instant::now();
    match motion::estimate(planner, &chans, 0.0, 24_000.0, &cfg.call, &model, &o, &MotionConfig { fraction: cfg.fraction, ..MotionConfig::default() }) {
        Ok(est) => {
            // Truth in the estimate's gnomonic tangent-plane coordinates.
            let ue = unit_from_az_el(est.az_deg, est.el_deg);
            let (f1, f2) = tangent_basis(ue);
            let th = |u: [f64; 3]| -> [f64; 2] { [dot(f1, u) / dot(ue, u), dot(f2, u) / dot(ue, u)] };
            let a = th(dir_at(est.segments[0].centre_ms * 1e-3));
            let bb = th(dir_at(est.segments[1].centre_ms * 1e-3));
            trial.truth_d_deg = [(bb[0] - a[0]).to_degrees(), (bb[1] - a[1]).to_degrees()];
            trial.est = Some(est);
        }
        Err(e) => trial.error = Some(e),
    }
    trial.ms = t.elapsed().as_secs_f64() * 1e3;
    let _ = dist;
    trial
}

/// Monte Carlo summary of trials of one configuration.
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct MotionStats {
    pub trials: usize,
    pub estimated: usize,
    /// Mean and std of the error (estimate - truth) along the true travel
    /// direction and across it, deg. (For a still source "along" is the
    /// random travel direction drawn for the trial.)
    pub along_mean_deg: f64,
    pub along_sd_deg: f64,
    pub perp_mean_deg: f64,
    pub perp_sd_deg: f64,
    /// Standard error of along_mean_deg.
    pub along_se_deg: f64,
    /// Median stated 1-sigma per axis (sqrt of the mean of the covariance's
    /// diagonal): with the chi^2 scaling, and from the noise alone.
    pub sigma_deg: f64,
    pub sigma_noise_deg: f64,
    /// std of error / stated sigma, pooled over both axes (1 = honest).
    pub z_sd: f64,
    pub z_sd_noise: f64,
    /// Share of trials whose error lies inside the stated 95 % ellipse.
    pub cover95: f64,
    /// Rate estimated along the true travel direction: mean, deg/s, and its
    /// ratio to the truth (NaN for a still source).
    pub rate_along_mean: f64,
    pub rate_ratio: f64,
    /// Median |d| / sigma (significance) and Mahalanobis distance.
    pub significance_median: f64,
    /// Share with Mahalanobis distance > 2.45 (p < 5 %).
    pub detected: f64,
    /// Median lever arm (timing centres), ms; median chi^2/dof; segment SNRs (dB).
    pub dt_ms: f64,
    pub chi2_dof: f64,
    pub snr_early_db: f64,
    pub snr_late_db: f64,
    /// Minimum detectable rate at 2 sigma (empirical: 2 x the pooled error
    /// std / dt), deg/s; and from the stated sigma.
    pub mdr_2sigma_deg_s: f64,
    pub mdr_stated_deg_s: f64,
    pub ms_median: f64,
    pub accepted: usize,
    pub errors: Vec<String>,
}

fn median(mut v: Vec<f64>) -> f64 {
    if v.is_empty() {
        return f64::NAN;
    }
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    v[v.len() / 2]
}

fn mean_sd(v: &[f64]) -> (f64, f64) {
    let n = v.len() as f64;
    if v.is_empty() {
        return (f64::NAN, f64::NAN);
    }
    let m = v.iter().sum::<f64>() / n;
    (m, (v.iter().map(|x| (x - m).powi(2)).sum::<f64>() / (n - 1.0).max(1.0)).sqrt())
}

pub fn summarize(trials: &[MotionTrial]) -> MotionStats {
    let mut s = MotionStats { trials: trials.len(), ..Default::default() };
    let (mut along, mut perp, mut z, mut zn, mut sig, mut sign, mut rate, mut signif, mut dts, mut chis, mut se, mut sl, mut ms) =
        (vec![], vec![], vec![], vec![], vec![], vec![], vec![], vec![], vec![], vec![], vec![], vec![], vec![]);
    let (mut cover, mut det) = (0usize, 0usize);
    for t in trials {
        if t.accepted {
            s.accepted += 1;
        }
        let Some(e) = &t.est else {
            if let Some(err) = &t.error {
                if !s.errors.contains(err) {
                    s.errors.push(err.clone());
                }
            }
            continue;
        };
        s.estimated += 1;
        let d = e.raw.d_deg;
        let err = [d[0] - t.truth_d_deg[0], d[1] - t.truth_d_deg[1]];
        // Travel direction in the tangent plane (the truth's, else the drawn one).
        let tn = t.truth_d_deg[0].hypot(t.truth_d_deg[1]);
        let dir = if tn > 1e-9 { [t.truth_d_deg[0] / tn, t.truth_d_deg[1] / tn] } else { [t.travel_deg.to_radians().cos(), t.travel_deg.to_radians().sin()] };
        let a = err[0] * dir[0] + err[1] * dir[1];
        let p = -err[0] * dir[1] + err[1] * dir[0];
        along.push(a);
        perp.push(p);
        let c = e.raw.cov_deg2;
        let k = if e.raw.sigma_deg > 0.0 { (e.raw.sigma_noise_deg / e.raw.sigma_deg).powi(2) } else { 1.0 };
        let var_along = dir[0] * dir[0] * c[0][0] + 2.0 * dir[0] * dir[1] * c[0][1] + dir[1] * dir[1] * c[1][1];
        let var_perp = dir[1] * dir[1] * c[0][0] - 2.0 * dir[0] * dir[1] * c[0][1] + dir[0] * dir[0] * c[1][1];
        z.push(a / var_along.sqrt());
        z.push(p / var_perp.sqrt());
        zn.push(a / (k * var_along).sqrt());
        zn.push(p / (k * var_perp).sqrt());
        sig.push((0.5 * (c[0][0] + c[1][1])).sqrt());
        sign.push((0.5 * k * (c[0][0] + c[1][1])).sqrt());
        let det_c = c[0][0] * c[1][1] - c[0][1] * c[1][0];
        let m2 = (c[1][1] * err[0] * err[0] - 2.0 * c[0][1] * err[0] * err[1] + c[0][0] * err[1] * err[1]) / det_c;
        if m2 <= 2.448f64.powi(2) {
            cover += 1;
        }
        if e.raw.mahalanobis > 2.448 {
            det += 1;
        }
        rate.push((d[0] * dir[0] + d[1] * dir[1]) / (e.dt_ms * 1e-3));
        signif.push(e.raw.significance);
        dts.push(e.dt_ms);
        chis.push(e.chi2_dof);
        se.push(e.segments[0].snr_db);
        sl.push(e.segments[1].snr_db);
        ms.push(t.ms);
    }
    let n = s.estimated.max(1) as f64;
    (s.along_mean_deg, s.along_sd_deg) = mean_sd(&along);
    (s.perp_mean_deg, s.perp_sd_deg) = mean_sd(&perp);
    s.along_se_deg = s.along_sd_deg / n.sqrt();
    s.sigma_deg = median(sig);
    s.sigma_noise_deg = median(sign);
    s.z_sd = (z.iter().map(|x| x * x).sum::<f64>() / z.len().max(1) as f64).sqrt();
    s.z_sd_noise = (zn.iter().map(|x| x * x).sum::<f64>() / zn.len().max(1) as f64).sqrt();
    s.cover95 = cover as f64 / n;
    s.detected = det as f64 / n;
    let rate_true = trials.first().map_or(0.0, |t| t.rate_deg_s);
    s.rate_along_mean = mean_sd(&rate).0;
    s.rate_ratio = if rate_true > 0.0 { s.rate_along_mean / rate_true } else { f64::NAN };
    s.significance_median = median(signif);
    s.dt_ms = median(dts);
    s.chi2_dof = median(chis);
    s.snr_early_db = median(se);
    s.snr_late_db = median(sl);
    let pooled = ((s.along_sd_deg.powi(2) + s.perp_sd_deg.powi(2)) / 2.0).sqrt();
    s.mdr_2sigma_deg_s = 2.0 * pooled / (s.dt_ms * 1e-3);
    s.mdr_stated_deg_s = 2.0 * s.sigma_deg / (s.dt_ms * 1e-3);
    s.ms_median = median(ms);
    s
}

/// Rooms of the motion study.
pub fn room_named(name: &str) -> Option<(Room, Vec<f64>)> {
    let free = Room { table_z_mm: None, wall_x_mm: None, ..Room::default() };
    let g = pacal_core::geometry::Geometry::nominal();
    let zlow = g.mics.iter().map(|m| m.pos_mm[2]).fold(f64::INFINITY, f64::min);
    Some(match name {
        "free" => (free, Vec::new()),
        // The controller board ~4.5-7.75 cm under the ports: a hard plate 6 cm under the lowest ones.
        "board" => (Room { table_z_mm: Some(zlow - 60.0), table_coef: 0.6, ..free }, Vec::new()),
        // Each microphone's phase delay drifts with frequency (+-1 us per kHz, fixed pattern).
        "disp" => (free, vec![0.9, -0.6, 0.3, -1.0, 0.7, -0.2, 0.5, -0.6]),
        // A reverberant room (walls, ceiling, a floor 40 cm under the ports, RT60 0.6 s tail).
        "reverb" => (Room::reverberant(Some(zlow - 400.0), 0.5), Vec::new()),
        _ => return None,
    })
}

/// Call of the motion study by name and duration (ms; ignored for the bird calls).
pub fn call_named(name: &str, dur_ms: f64) -> Option<CallSpec> {
    let d = dur_ms * 1e-3;
    Some(match name {
        "chirp" => CallSpec::Chirp { f0: 2000.0, f1: 10_000.0, dur: d },
        "motion" | "sweeps" => CallSpec::Sweeps { f0: 2000.0, f1: 10_000.0, dur: d, count: 3 },
        "noise" => CallSpec::Noise { f0: 2000.0, f1: 10_000.0, dur: d, seed: 7 },
        other => CallSpec::preset(other)?,
    })
}
