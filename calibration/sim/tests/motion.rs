//! The Returns mode's motion analysis on simulated moving sources
//! (`pacal_sim::motion`): the moving-source renderer, unbiasedness and the
//! stated sigma against Monte Carlo, and the frequency confound (a chirp's
//! thirds are different bands; the 3-sweep call's are not).

use pacal_core::dsp::{fft_real, next_pow2};
use pacal_core::signals::CallSpec;
use pacal_sim::motion::{call_named, room_named, run_motion_trial, summarize, MotionTrialConfig};
use pacal_sim::synth::{render_call, render_moving, Room, Scene, Truth};
use rustfft::FftPlanner;

/// Cross-correlation lag (us) of two signals at 48 kHz around zero (parabolic peak).
fn lag_us(a: &[f64], b: &[f64]) -> f64 {
    let n = next_pow2(a.len().max(b.len()) * 2);
    let mut p = FftPlanner::new();
    let (x, y) = (fft_real(&mut p, a, n), fft_real(&mut p, b, n));
    let z: Vec<_> = x.iter().zip(&y).map(|(u, v)| u * v.conj()).collect();
    let c = pacal_core::dsp::ifft(&mut p, z);
    let v = |i: i64| c[i.rem_euclid(n as i64) as usize].re;
    let i = (-200..=200).max_by(|&a, &b| v(a).partial_cmp(&v(b)).unwrap()).unwrap();
    let (l, m, r) = (v(i - 1), v(i), v(i + 1));
    (i as f64 + 0.5 * (l - r) / (l - 2.0 * m + r)) / 48_000.0 * 1e6
}

/// A still path through the moving-source renderer equals the exact (FFT)
/// renderer; dispersion delays a channel by its slope x (f - 6 kHz) in both.
#[test]
fn moving_renderer_matches_fixed_one() {
    let mut scene = Scene::new(Truth::zero());
    scene.room = Room { table_z_mm: Some(-300.0), wall_x_mm: Some(1500.0), ..Room::default() };
    let call = CallSpec::preset("motion90").unwrap();
    let src = scene.source_at(40.0, 35.0, 900.0);
    let mut p = FftPlanner::new();
    let a = render_call(&mut p, &scene, &call, src, 20_000.3);
    let b = render_moving(&mut p, &scene, &call, &|_| src, 20_000.3);
    let (mut md, mut mx) = (0.0f64, 0.0f64);
    for c in 0..8 {
        for (i, v) in b.chans[c].iter().enumerate() {
            let j = i as i64 + b.start - a.start;
            if j >= 0 && (j as usize) < a.chans[c].len() {
                md = md.max((v - a.chans[c][j as usize]).abs());
                mx = mx.max(v.abs());
            }
        }
    }
    assert!(md < 1e-4 * mx, "max difference {md} of {mx}");
    // Dispersion: +1 us/kHz on channel 0 delays a 3 kHz tone burst by -3 us
    // and a 9 kHz one by +3 us relative to the plain channel.
    let mut d = scene.clone();
    d.room = Room { table_z_mm: None, wall_x_mm: None, ..Room::default() };
    let mut plain = d.clone();
    plain.dispersion_us_per_khz = Vec::new();
    d.dispersion_us_per_khz = vec![1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0];
    for (f0, f1, want) in [(2500.0, 3500.0, -3.0), (8500.0, 9500.0, 3.0)] {
        let tone = CallSpec::Chirp { f0, f1, dur: 0.03 };
        for moving in [false, true] {
            let r = |s: &Scene, p: &mut FftPlanner<f64>| if moving { render_moving(p, s, &tone, &|_| src, 20_000.0) } else { render_call(p, s, &tone, src, 20_000.0) };
            let (x, y) = (r(&d, &mut p), r(&plain, &mut p));
            let l = lag_us(&x.chans[0], &y.chans[0]);
            assert!((l - want).abs() < 0.6, "band {f0}-{f1} moving {moving}: lag {l:.2} us, want {want}");
        }
    }
}

fn trials(call: &CallSpec, rate: f64, room: &str, n: u64, seed: u64) -> pacal_sim::motion::MotionStats {
    let (room, disp) = room_named(room).unwrap();
    let mut p = FftPlanner::new();
    let rs: Vec<_> = (0..n)
        .map(|t| run_motion_trial(&MotionTrialConfig { call: call.clone(), rate_deg_s: rate, room: room.clone(), dispersion_us_per_khz: disp.clone(), seed: seed * 1000 + t, ..MotionTrialConfig::default() }, &mut p))
        .collect();
    summarize(&rs)
}

/// The 3-sweep call, 90 ms, a source 1 m away (high SNR), array model
/// nominal while the true array is off by 0.5 mm / 1 us: still and at
/// 30 deg/s the estimate is unbiased (rate within 3 %) and the stated sigma
/// covers the Monte Carlo spread (z about 1, never far above).
#[test]
fn unbiased_with_honest_sigma() {
    let call = call_named("motion", 90.0).unwrap();
    for rate in [0.0, 30.0] {
        let s = trials(&call, rate, "free", 12, 7);
        eprintln!("rate {rate}: {s:?}");
        assert_eq!(s.estimated, 12, "{:?}", s.errors);
        assert!(s.along_mean_deg.abs() < 3.0 * s.along_se_deg + 0.005, "bias {} (se {})", s.along_mean_deg, s.along_se_deg);
        assert!(s.z_sd > 0.3 && s.z_sd < 1.6, "z sd {}", s.z_sd);
        assert!(s.cover95 >= 0.75, "coverage {}", s.cover95);
        if rate > 0.0 {
            assert!((s.rate_ratio - 1.0).abs() < 0.03, "rate ratio {}", s.rate_ratio);
            assert!(s.detected > 0.99);
        } else {
            assert!(s.detected < 0.25 && s.sigma_deg < 0.03, "{} {}", s.detected, s.sigma_deg);
        }
    }
}

/// Frequency confound: a hard plate 6 cm under the ports (like the
/// controller board) or per-microphone dispersion (+-1 us/kHz) make a still
/// source "move" between a chirp's first third (2-4.7 kHz) and last
/// (7.3-10 kHz) by up to degrees; the 3-sweep call, whose thirds are the
/// same sweep, sees the same effect in both and stays at its noise.
#[test]
fn frequency_confound_chirp_vs_sweeps() {
    for room in ["board", "disp"] {
        let chirp = trials(&call_named("chirp", 90.0).unwrap(), 0.0, room, 8, 3);
        let sweeps = trials(&call_named("motion", 90.0).unwrap(), 0.0, room, 8, 3);
        let spread = |s: &pacal_sim::motion::MotionStats| (s.along_sd_deg.powi(2) + s.perp_sd_deg.powi(2)).sqrt();
        eprintln!("{room}: chirp null spread {:.3} deg, sweeps {:.3} deg (sweeps z {:.2})", spread(&chirp), spread(&sweeps), sweeps.z_sd);
        assert!(spread(&chirp) > 0.2, "{room}: chirp {}", spread(&chirp));
        assert!(spread(&sweeps) < 0.03 && sweeps.z_sd < 1.6, "{room}: sweeps {} z {}", spread(&sweeps), sweeps.z_sd);
        // The chi^2 of the arrival differences sees the chirp's misfit and widens its sigma.
        assert!(chirp.chi2_dof > 20.0 && chirp.sigma_deg > 5.0 * sweeps.sigma_deg, "{room}: chirp chi2 {} sigma {}", chirp.chi2_dof, chirp.sigma_deg);
    }
}
