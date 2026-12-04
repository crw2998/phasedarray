//! Offline end-to-end evaluation: synthesise calls from random unknown
//! positions, pass them through the firmware decimator and the server's
//! detection / TDOA / direction / solver code, and compare with the truth.

use crate::synth::{mix, render_call, Rng, Room, Scene, Shadow, Truth, FS48};
use pacal_core::coverage::Verdict;
use pacal_core::direction;
use pacal_core::geometry::{angle_between_deg, az_el_of, sound_speed_mm_per_us, Gauge};
use pacal_core::session;
use pacal_core::signals::CallSpec;
use pacal_core::solver::{self, CallObs, SolverConfig};
use pacal_proto::halfband::Decimator;
use pacal_proto::CHANNELS;
use rustfft::FftPlanner;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum Dist {
    /// Azimuth uniform, elevation 5..85 deg (uniform in sin(el) above 5 deg).
    Full,
    /// Only overhead: elevation 50..85 deg.
    HighOnly,
    /// Only low: elevation 5..25 deg.
    LowOnly,
    /// One side: azimuth within +-60 deg of the front (-Y), any elevation.
    OneSide,
    /// Fixed elevation band 25..40 deg, all azimuths (a person walking around at chest height).
    Ring,
}

impl Dist {
    pub fn sample(&self, rng: &mut Rng) -> (f64, f64) {
        let el_uniform_area = |rng: &mut Rng, lo: f64, hi: f64| {
            let (a, b) = (lo.to_radians().sin(), hi.to_radians().sin());
            (a + (b - a) * rng.u()).asin().to_degrees()
        };
        match self {
            Dist::Full => (360.0 * rng.u(), el_uniform_area(rng, 5.0, 85.0)),
            Dist::HighOnly => (360.0 * rng.u(), el_uniform_area(rng, 50.0, 85.0)),
            Dist::LowOnly => (360.0 * rng.u(), el_uniform_area(rng, 5.0, 25.0)),
            Dist::OneSide => (270.0 + 120.0 * (rng.u() - 0.5), el_uniform_area(rng, 5.0, 85.0)),
            Dist::Ring => (360.0 * rng.u(), 25.0 + 15.0 * rng.u()),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct EvalConfig {
    pub calls: usize,
    pub dist: Dist,
    pub seed: u64,
    pub pos_sigma_mm: f64,
    pub delay_sigma_us: f64,
    pub noise_lsb: f64,
    pub level_lsb_at_1m: f64,
    pub room: Room,
    pub call: CallSpec,
    pub range_mm: (f64, f64),
    /// Error of the phone-reported emission time (sync + output latency), s.
    pub event_error_s: f64,
    /// Height of the array's lowest ports above a reflecting surface, for the reflection guard.
    pub guard_height_mm: Option<f64>,
    /// Unmodelled per-arrival timing error, us (see Scene::jitter_us).
    pub jitter_us: f64,
    /// Direct-sound shadowing with a strong local echo on a few channels.
    pub shadow: Option<Shadow>,
    /// Skip the calibration solve (pick-quality studies only).
    pub no_solve: bool,
    /// Fraction of calls from below the array plane (elevation -60..0 deg,
    /// uniform in solid angle): the array tilted on its support for part of
    /// the run.
    pub below_frac: f64,
    /// Solver delay prior, us (None = solver default).
    pub delay_prior_us: Option<f64>,
    /// Append per-channel pick features (PACAL_PICK_DIAG=1) with truth
    /// labels to this CSV file.
    pub dump_features: Option<String>,
}

impl Default for EvalConfig {
    fn default() -> Self {
        Self {
            calls: 60,
            dist: Dist::Full,
            seed: 1,
            pos_sigma_mm: 1.0,
            delay_sigma_us: 5.0,
            noise_lsb: 4.0,
            level_lsb_at_1m: 150.0,
            room: Room::default(),
            call: CallSpec::default(),
            range_mm: (500.0, 2000.0),
            event_error_s: 0.08,
            guard_height_mm: None,
            jitter_us: 0.0,
            shadow: None,
            no_solve: false,
            below_frac: 0.0,
            delay_prior_us: None,
            dump_features: None,
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct EvalResult {
    pub calls: usize,
    pub detected: usize,
    pub used: usize,
    pub solved: bool,
    pub error: Option<String>,
    /// RMS over the 24 coordinates of |true - nominal| (gauge-projected): the
    /// error you would have without calibration.
    pub uncalibrated_pos_rms_mm: f64,
    pub pos_rms_err_mm: f64,
    pub pos_max_err_mm: f64,
    pub uncalibrated_delay_rms_us: f64,
    pub delay_rms_err_us: f64,
    pub delay_max_err_us: f64,
    pub reported_max_sigma_pos_mm: f64,
    pub reported_max_sigma_delay_us: f64,
    /// Fraction of the 32 estimates whose error is within 1.96 reported sigma.
    pub within_95: f64,
    pub sigma_us: f64,
    pub dir_err_median_nominal_deg: f64,
    pub dir_err_median_calibrated_deg: f64,
    pub cone95_coverage_calibrated: f64,
    pub verdict: String,
    pub predicted_sigma_pos_mm: Option<f64>,
    pub predicted_sigma_delay_us: Option<f64>,
    pub cells_hit: usize,
    /// Median over calls of the largest arrival shift caused by reflection gating, us.
    pub median_gating_shift_us: f64,
    pub checks_failed: Vec<String>,
    /// Calls rejected by the per-call processing, with reasons.
    pub rejected: usize,
    pub reject_reasons: Vec<String>,
    /// Valid arrivals of accepted calls (against the truth, common offset
    /// removed): total, and how many are off by more than 20 us (wrong
    /// peaks that survived).
    pub arrivals_checked: usize,
    pub wrong_picks: usize,
    /// Median |arrival error| of valid arrivals in accepted calls, us.
    pub arrival_err_median_us: f64,
    /// Shadowed channels (echo beats the direct sound) in accepted calls:
    /// re-picked or still valid and right (< 20 us), dropped, wrong.
    pub shadowed_right: usize,
    pub shadowed_dropped: usize,
    pub shadowed_wrong: usize,
    /// Calls with shadowed channels that were rejected.
    pub shadowed_calls_rejected: usize,
    /// Fraction of accepted calls whose live direction (nominal model, as
    /// before the first solve) lies within its stated 95% cone.
    pub cone95_coverage_live: f64,
    pub cone95_median_live_deg: f64,
    /// Accepted calls with a live direction error above 10 deg.
    pub live_dir_err_over_10deg: usize,
    /// Accepted calls whose truth lies outside the live 95% cone:
    /// (error deg, cone95 deg, valid channels, re-picked, dropped, fit chi2/dof, wrong picks).
    pub uncovered: Vec<(f64, f64, usize, usize, usize, f64, usize)>,
    /// Mean per-call processing time (detection, arrivals, direction), ms.
    pub ms_per_call: f64,
    /// Median over accepted calls of |low-port minus high-port gating shift|, us.
    pub median_layer_shift_us: f64,
    /// Position error RMS split into horizontal (per axis) and z, mm.
    pub xy_rms_err_mm: f64,
    pub z_rms_err_mm: f64,
    /// Largest stated z sigma, mm, and the mean |posterior correlation| of
    /// each mic's z with its delay.
    pub max_sigma_z_mm: f64,
    pub mean_abs_corr_z_delay: f64,
    /// Accepted calls from below the array plane.
    pub below_used: usize,
    /// Surface-echo detector over accepted calls that could see it: count,
    /// median relative amplitude, median height (mm).
    pub surface_echo_calls: usize,
    pub surface_echo_median: f64,
    pub surface_echo_h_mm: f64,
}

fn median(mut v: Vec<f64>) -> f64 {
    if v.is_empty() {
        return f64::NAN;
    }
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    v[v.len() / 2]
}

/// One trial: new random truth, `cfg.calls` calls.
pub fn run_trial(cfg: &EvalConfig) -> EvalResult {
    let mut rng = Rng(cfg.seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1);
    let mut truth = Truth::random(&mut rng, cfg.pos_sigma_mm, cfg.delay_sigma_us, 1.0);
    let probe = Scene::new(Truth::zero());
    let gauge = Gauge::new(&probe.geom);
    // The array's absolute pose is unobservable: express the truth in the gauge frame.
    truth.delta_mm = gauge.project_positions(&truth.delta_mm);
    let true_delays_gauge = gauge.project_delays(&truth.delay_us);
    let mut scene = Scene::new(truth.clone());
    scene.noise_lsb = cfg.noise_lsb;
    scene.level_lsb_at_1m = cfg.level_lsb_at_1m;
    scene.room = cfg.room.clone();
    scene.jitter_us = cfg.jitter_us;
    scene.shadow = cfg.shadow.clone();
    let c = sound_speed_mm_per_us(scene.temp_c);
    let geom = scene.geom.clone();
    let mut planner = FftPlanner::new();
    let nominal = session::array_model(&geom, c, None);
    let mut res = EvalResult { calls: cfg.calls, ..Default::default() };
    let mut obs = Vec::new();
    let mut truth_dirs = Vec::new();
    let mut arrivals = Vec::new();
    let mut nominal_err = Vec::new();
    let mut est_dirs = Vec::new();
    let mut dirs_live = Vec::new();
    let mut all_arrivals = Vec::new();
    let mut arr_errs = Vec::new();
    let mut live_cover = 0usize;
    let mut cones = Vec::new();
    let mut ms = 0.0;
    for _k in 0..cfg.calls {
        let (az, mut el) = cfg.dist.sample(&mut rng);
        if cfg.below_frac > 0.0 && rng.u() < cfg.below_frac {
            el = ((-60f64).to_radians().sin() * rng.u()).asin().to_degrees();
        }
        let range = cfg.range_mm.0 + (cfg.range_mm.1 - cfg.range_mm.0) * rng.u();
        let src = scene.source_at(az, el, range);
        // Window as the server would cut it around a reported emission time.
        let emit = 20_000.0 + 1000.0 * rng.u();
        let reported = emit + cfg.event_error_s * FS48 * (2.0 * rng.u() - 1.0);
        let w0 = (reported - 0.25 * FS48) as i64;
        let wlen = (0.75 * FS48) as usize + (cfg.call.duration() * FS48) as usize;
        let rendered = render_call(&mut planner, &scene, &cfg.call, src, emit);
        // 300 frames of decimator warm-up before the window.
        let raw = mix(w0 - 300, wlen + 300, &[&rendered], scene.noise_lsb, &mut rng);
        let mut d = Decimator::new();
        let mut out = Vec::new();
        d.process(&raw, &mut out);
        let skip = 150;
        let frames = out.len() / CHANNELS - skip;
        let chans: Vec<Vec<f64>> = (0..CHANNELS).map(|ch| (0..frames).map(|f| out[(f + skip) * CHANNELS + ch] as f64).collect()).collect();
        let t = std::time::Instant::now();
        let outcome = session::process_call(&mut planner, &chans, 0.0, 24_000.0, &cfg.call, &nominal, None, false);
        ms += t.elapsed().as_secs_f64() * 1e3;
        let Some(o) = outcome else { continue };
        let any_shadow = rendered.shadowed.iter().any(|&b| b);
        if let (Some(path), Some(g)) = (&cfg.dump_features, o.arrivals.as_ref().and_then(|a| a.diag.as_ref())) {
            let ta = scene.true_arrivals(src);
            let diffs: Vec<f64> = (0..CHANNELS).filter(|&c| g.pre_valid[c]).map(|c| g.pre_a_us[c] - ta[c]).collect();
            let off = median(diffs);
            let mut rows = String::new();
            for c in 0..CHANNELS {
                if !g.pre_valid[c] {
                    continue;
                }
                let e = g.pre_a_us[c] - ta[c] - off;
                rows.push_str(&format!(
                    "{},{},{},{:.2},{},{:.2},{},{:.2},{:.2},{:.2},{:.2},{:.2},{:.3},{},{:.2}\n",
                    cfg.seed,
                    c,
                    rendered.shadowed[c] as u8,
                    e,
                    if e.abs() > 20.0 { "1" } else if e.abs() < 6.0 { "0" } else { "amb" },
                    g.geo_resid_us[c],
                    g.geo_inlier[c] as u8,
                    g.height_db[c],
                    g.local_max_ratio_db[c],
                    g.earlier_ratio_db[c],
                    g.band_level_db[c],
                    g.subband_spread_us[c],
                    g.coherence[c],
                    el.round(),
                    g.ms
                ));
            }
            use std::io::Write;
            let new = !std::path::Path::new(path).exists();
            if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
                if new {
                    let _ = f.write_all(b"seed,ch,shadowed,err_us,label,live_geo_resid_us,live_geo_inlier,height_db,local_max_ratio_db,earlier_ratio_db,band_level_db,subband_spread_us,coherence,el_deg,diag_ms\n");
                }
                let _ = f.write_all(rows.as_bytes());
            }
        }
        if let Some(a) = &o.arrivals {
            all_arrivals.push(a.clone());
        }
        if !o.ok {
            res.rejected += 1;
            res.reject_reasons.push(o.reject.clone().unwrap_or_default());
            if any_shadow {
                res.shadowed_calls_rejected += 1;
            }
            continue;
        }
        let (Some(arr), Some(est)) = (o.arrivals, o.direction) else { continue };
        res.detected += 1;
        // Arrival errors against the truth (common offset removed).
        let ta = scene.true_arrivals(src);
        let diffs: Vec<f64> = (0..CHANNELS).filter(|&c| arr.valid[c]).map(|c| arr.a_us[c] - ta[c]).collect();
        let off = median(diffs.clone());
        for c in 0..CHANNELS {
            let e = (arr.a_us[c] - ta[c] - off).abs();
            if arr.valid[c] {
                res.arrivals_checked += 1;
                arr_errs.push(e);
                if e > 20.0 {
                    res.wrong_picks += 1;
                }
            }
            if rendered.shadowed[c] {
                if !arr.valid[c] {
                    res.shadowed_dropped += 1;
                } else if e > 20.0 {
                    res.shadowed_wrong += 1;
                } else {
                    res.shadowed_right += 1;
                }
            }
        }
        let u_true = {
            let cen = geom.centroid();
            [src[0] - cen[0], src[1] - cen[1], src[2] - cen[2]]
        };
        let err = angle_between_deg(pacal_core::geometry::unit_from_az_el(est.az_deg, est.el_deg), u_true);
        if err <= est.cone95_deg {
            live_cover += 1;
        } else {
            let wrong = (0..CHANNELS).filter(|&c| arr.valid[c] && (arr.a_us[c] - ta[c] - off).abs() > 20.0).count();
            let n = |v: &[bool; CHANNELS]| v.iter().filter(|&&b| b).count();
            res.uncovered.push((err, est.cone95_deg, n(&arr.valid), n(&arr.repicked), n(&arr.dropped), est.fit_chi2_dof, wrong));
        }
        if err > 10.0 {
            res.live_dir_err_over_10deg += 1;
        }
        cones.push(est.cone95_deg);
        if el < 0.0 {
            res.below_used += 1;
        }
        nominal_err.push(err);
        est_dirs.push((est.az_deg, est.el_deg));
        dirs_live.push(est.clone());
        truth_dirs.push(u_true);
        obs.push(CallObs { a_us: arr.a_us, valid: arr.valid, weight: 1.0, init_source_mm: est.source_mm });
        arrivals.push(arr);
    }
    res.ms_per_call = ms / cfg.calls.max(1) as f64;
    res.arrival_err_median_us = median(arr_errs);
    res.cone95_coverage_live = live_cover as f64 / res.detected.max(1) as f64;
    res.cone95_median_live_deg = median(cones);
    // Relative weights from each call's pair-closure sigma.
    let med_sig = median(arrivals.iter().map(|a| a.pair_sigma_us).collect());
    for (o, a) in obs.iter_mut().zip(&arrivals) {
        o.weight = (med_sig / a.pair_sigma_us).powi(2).clamp(0.25, 4.0);
    }
    if let Some(h) = cfg.guard_height_mm {
        for ((o, &(_, el)), _) in obs.iter_mut().zip(&est_dirs).zip(&arrivals) {
            o.weight *= pacal_core::solver::reflection_guard_weight(h, el, cfg.call.band(), c);
        }
    }
    res.dir_err_median_nominal_deg = median(nominal_err);
    res.median_gating_shift_us = median(arrivals.iter().map(|a| a.gating_shift_us).collect());
    res.median_layer_shift_us = median(arrivals.iter().map(|a| a.layer_shift_us.abs()).collect());
    let echoes: Vec<(f64, f64)> = arrivals.iter().filter_map(|a| a.surface_echo).collect();
    res.surface_echo_calls = echoes.len();
    res.surface_echo_median = median(echoes.iter().map(|e| e.1).collect());
    res.surface_echo_h_mm = median(echoes.iter().map(|e| e.0).collect());
    if cfg.no_solve {
        return res;
    }
    let n = CHANNELS as f64;
    res.uncalibrated_pos_rms_mm = (truth.delta_mm.iter().flat_map(|d| d.iter()).map(|v| v * v).sum::<f64>() / (3.0 * n)).sqrt();
    res.uncalibrated_delay_rms_us = (true_delays_gauge.iter().map(|v| v * v).sum::<f64>() / n).sqrt();
    let mut scfg = SolverConfig { c_mm_per_us: c, ..Default::default() };
    if let Some(p) = cfg.delay_prior_us {
        scfg.sigma_delay_prior_us = p.max(1e-3);
    }
    let sol = match solver::solve(&geom, &obs, &scfg) {
        Ok(s) => s,
        Err(e) => {
            res.error = Some(e.to_string());
            return res;
        }
    };
    res.solved = true;
    res.used = sol.n_calls_used;
    res.sigma_us = sol.sigma_us;
    let mut sq = 0.0;
    let mut mx: f64 = 0.0;
    let mut within = 0;
    for (i, m) in sol.mics.iter().enumerate() {
        for k in 0..3 {
            let e = m.delta_mm[k] - truth.delta_mm[i][k];
            sq += e * e;
            mx = mx.max(e.abs());
            if e.abs() <= 1.96 * m.sigma_mm[k] {
                within += 1;
            }
        }
    }
    res.pos_rms_err_mm = (sq / (3.0 * n)).sqrt();
    let (mut sxy, mut sz) = (0.0, 0.0);
    for (i, m) in sol.mics.iter().enumerate() {
        sxy += (m.delta_mm[0] - truth.delta_mm[i][0]).powi(2) + (m.delta_mm[1] - truth.delta_mm[i][1]).powi(2);
        sz += (m.delta_mm[2] - truth.delta_mm[i][2]).powi(2);
    }
    res.xy_rms_err_mm = (sxy / (2.0 * n)).sqrt();
    res.z_rms_err_mm = (sz / n).sqrt();
    res.max_sigma_z_mm = sol.mics.iter().map(|m| m.sigma_mm[2]).fold(0.0, f64::max);
    res.mean_abs_corr_z_delay = sol.mics.iter().map(|m| m.corr_z_delay.abs()).sum::<f64>() / n;
    res.pos_max_err_mm = mx;
    let mut sq = 0.0;
    let mut mx: f64 = 0.0;
    for (i, m) in sol.mics.iter().enumerate() {
        let e = m.delay_us - true_delays_gauge[i];
        sq += e * e;
        mx = mx.max(e.abs());
        if e.abs() <= 1.96 * m.sigma_delay_us {
            within += 1;
        }
    }
    res.delay_rms_err_us = (sq / n).sqrt();
    res.delay_max_err_us = mx;
    res.within_95 = within as f64 / 32.0;
    res.reported_max_sigma_pos_mm = sol.max_sigma_pos_mm;
    res.reported_max_sigma_delay_us = sol.max_sigma_delay_us;
    // Directions with the calibrated model.
    let cal = session::array_model(&geom, c, Some(&sol));
    let mut errs = Vec::new();
    let mut inside = 0;
    for (a, u) in arrivals.iter().zip(&truth_dirs) {
        let est = direction::estimate(&cal, a);
        let e = angle_between_deg(pacal_core::geometry::unit_from_az_el(est.az_deg, est.el_deg), *u);
        if e <= est.cone95_deg {
            inside += 1;
        }
        errs.push(e);
    }
    res.cone95_coverage_calibrated = inside as f64 / errs.len().max(1) as f64;
    res.dir_err_median_calibrated_deg = median(errs);
    let pred = solver::predicted_precision(&geom, &sol.sources_mm, sol.sigma_us.max(0.5), &scfg).map(|p| (p.0, p.1));
    let reflection = Some((res.median_gating_shift_us, median(arrivals.iter().map(|a| a.pair_sigma_us).collect())));
    let _ = (pred, reflection);
    let all: Vec<&pacal_core::tdoa::Arrivals> = all_arrivals.iter().collect();
    let mut cov = session::assess_coverage(&geom, c, &arrivals.iter().zip(&dirs_live).collect::<Vec<_>>(), &all, Some(&sol));
    session::add_call_check(&mut cov, &cfg.call);
    res.verdict = match cov.verdict {
        Verdict::Good => "good",
        Verdict::Almost => "almost",
        Verdict::Collecting => "collecting",
    }
    .into();
    res.predicted_sigma_pos_mm = cov.predicted_sigma_pos_mm;
    res.predicted_sigma_delay_us = cov.predicted_sigma_delay_us;
    res.cells_hit = cov.cells_hit;
    res.checks_failed = cov.checks.iter().filter(|c| !c.ok).map(|c| c.detail.clone()).collect();
    let _ = az_el_of;
    res
}
