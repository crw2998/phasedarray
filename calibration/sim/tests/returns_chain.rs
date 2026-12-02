//! Returns views on simulated calls that went through the whole device
//! chain: 48 kHz rendering with the phone-speaker filter, reflectors, the
//! firmware's halfband decimator and packetiser, then the server's probe
//! analysis (`pacal_core::returns::analyze_probe`).

use pacal_core::geometry::{angle_between_deg, dist, sound_speed_mm_per_us};
use pacal_core::returns::{analyze_probe, payload, Flag, ReturnsConfig};
use pacal_core::session;
use pacal_core::signals::CallSpec;
use pacal_proto::CHANNELS;
use pacal_sim::device::DeviceEmu;
use pacal_sim::synth::{mix, render_call, Plane, Rng, Room, Scene, Shadow, Truth};
use rustfft::FftPlanner;

/// One call from `src`, emitted `0.5 s + shift_us` into the stream, through
/// the device chain: the server's search window (24 kHz channels, its first
/// frame) and the channels whose direct sound was shadowed (chosen per call
/// from the emission time).
fn capture(scene: &Scene, call: &CallSpec, src: [f64; 3], seed: u64, shift_us: f64) -> (Vec<Vec<f64>>, usize, [bool; CHANNELS]) {
    let t0 = 1.8e15;
    let mut emu = DeviceEmu::new(1, t0, 0.0, seed);
    let emit_us = t0 + 0.5e6 + shift_us;
    let mut planner = FftPlanner::new();
    let rendered = render_call(&mut planner, scene, call, src, emu.input_at(emit_us));
    let mut rng = Rng(seed ^ 0x5bd1);
    let mut frames24: Vec<i16> = Vec::new();
    for k in 0..12 {
        let frames = mix(k * 4800, 4800, &[&rendered], scene.noise_lsb, &mut rng);
        for b in emu.feed(&frames) {
            frames24.extend(pacal_proto::packet::parse(&b).unwrap().0.samples);
        }
    }
    let f0 = (emu.input_at(emit_us) / 2.0 - 0.15 * 24_000.0) as usize;
    let len = (0.65 * 24_000.0) as usize;
    let chans: Vec<Vec<f64>> = (0..CHANNELS).map(|c| (f0..f0 + len).map(|f| frames24[f * CHANNELS + c] as f64).collect()).collect();
    (chans, f0, rendered.shadowed)
}

#[test]
fn ceiling_echo_through_the_device_chain() {
    let mut scene = Scene::new(Truth::zero());
    scene.room.table_z_mm = None;
    scene.room.wall_x_mm = None;
    let cen = scene.geom.centroid();
    let ceiling = Plane::axis(2, cen[2] + 1100.0, 0.5);
    scene.room.planes.push(ceiling);
    let call = CallSpec::default();
    let src = scene.source_at(250.0, 35.0, 1000.0);
    let img = ceiling.image(src);
    let (chans, f0, _) = capture(&scene, &call, src, 9, 0.0);
    let mut planner = FftPlanner::new();
    let c = sound_speed_mm_per_us(scene.temp_c);
    // The nominal model a session starts with.
    let model = session::array_model(&scene.geom, c, None);
    let t = std::time::Instant::now();
    let out = analyze_probe(&mut planner, &chans, f0 as f64, 24_000.0, &call, &model, false, &ReturnsConfig::default());
    eprintln!("analyze_probe: {:.0} ms", t.elapsed().as_secs_f64() * 1e3);
    assert!(out.accepted, "{:?}", out.reject);
    // A clean call: the validation changed nothing, so no raw picks.
    assert!(out.raw_arrivals.is_none());
    let r = out.returns.as_ref().unwrap();
    let rel = |p: [f64; 3]| [p[0] - cen[0], p[1] - cen[1], p[2] - cen[2]];
    let fit = r.fit.as_ref().unwrap();
    let u_fit = pacal_core::geometry::unit_from_az_el(fit.az_deg, fit.el_deg);
    assert!(angle_between_deg(u_fit, rel(src)) < 1.0);
    let want_db = 20.0 * (ceiling.coef * dist(src, cen) / dist(img, cen)).log10();
    for ch in &r.channels {
        assert_eq!(ch.flag, Flag::Ok, "ch {} pick {:?}", ch.channel, ch.pick_us);
        let m = scene.geom.mics[ch.channel].pos_mm;
        let want_t = (dist(img, m) - dist(src, m)) / c;
        // A: the strongest other peak is the ceiling echo.
        let pk = ch.peaks[0][0];
        assert!((pk.t_us - want_t).abs() < 8.0, "ch {}: peaks {:?}, want {want_t:.1}", ch.channel, ch.peaks[0]);
        assert!((pk.db - ch.direct_db[0] - want_db).abs() < 2.5, "ch {} echo {:.1} dB re direct, want {want_db:.1}", ch.channel, pk.db - ch.direct_db[0]);
        // B: the middle band's ridge sits on it.
        let g = &r.correlogram.coarse;
        let row = &r.correlogram.coarse_db[ch.channel][6];
        let k = ((want_t - g.t0_us) / g.dt_us).round() as usize;
        let imax = (k - 3..=k + 3).max_by(|&a, &b| row[a].partial_cmp(&row[b]).unwrap()).unwrap();
        assert!((g.t(imax) - want_t).abs() <= 2.0 * g.dt_us, "ch {} band 6 ridge at {}", ch.channel, g.t(imax));
    }
    // C: the slice holding it peaks at the image direction.
    let t_cen = (dist(img, cen) - dist(src, cen)) / c / 1000.0;
    let s = r.srp.slices.iter().find(|s| s.t0_ms <= t_cen && t_cen < s.t1_ms).unwrap();
    let err = angle_between_deg(pacal_core::geometry::unit_from_az_el(s.peak_az_deg, s.peak_el_deg), rel(img));
    assert!(err < 5.0, "slice {}-{} ms: peak az {:.1} el {:.1} ({err:.1} deg off)", s.t0_ms, s.t1_ms, s.peak_az_deg, s.peak_el_deg);
    assert!((s.level_db - want_db).abs() < 3.0, "level {:.1} dB, want {want_db:.1}", s.level_db);
    // The phone payload stays small.
    let bytes = serde_json::to_vec(&payload(r, &scene.geom)).unwrap().len();
    eprintln!("payload {bytes} bytes");
    assert!(bytes < 120_000, "payload {bytes} bytes");
}

/// The probe's per-call processing is the calibration's own
/// (`session::process_call`, same result), and what its geometric
/// validation did shows in the views: an echo beats the direct sound on 1-3
/// channels per call (as on real hardware), the validation re-picks those
/// channels at the array model's prediction or drops them, and the views
/// report which, with the pick from before the validation (on the echo).
#[test]
fn validation_repicks_show_in_the_views() {
    let mut scene = Scene::new(Truth::zero());
    scene.room = Room { table_z_mm: Some(-400.0), wall_x_mm: None, ..Room::default() };
    scene.shadow = Some(Shadow { prob: 1.0, max_channels: 3, direct_gain: 0.3, echo_gain: 1.0, delay_us: (60.0, 400.0) });
    let call = CallSpec::default();
    let model = session::array_model(&scene.geom, sound_speed_mm_per_us(scene.temp_c), None);
    let mut planner = FftPlanner::new();
    let (mut changed, mut shadowed_n) = (0, 0);
    for (k, &(az, el)) in [(20.0, 30.0), (95.0, 55.0), (170.0, 15.0), (240.0, 40.0), (300.0, 70.0), (330.0, 25.0)].iter().enumerate() {
        let src = scene.source_at(az, el, 900.0 + 100.0 * k as f64);
        let (chans, f0, shadowed) = capture(&scene, &call, src, 31 + k as u64, 1700.0 * k as f64);
        shadowed_n += shadowed.iter().filter(|&&s| s).count();
        let out = analyze_probe(&mut planner, &chans, f0 as f64, 24_000.0, &call, &model, false, &ReturnsConfig::default());
        // Exactly what a calibration call gets.
        let direct = session::process_call(&mut planner, &chans, f0 as f64, 24_000.0, &call, &model, None, false);
        assert_eq!(serde_json::to_string(&out.call).unwrap(), serde_json::to_string(&direct).unwrap());
        let r = out.returns.as_ref().unwrap();
        let Some(a) = out.arrivals() else {
            eprintln!("az {az} el {el}: rejected ({:?}), fit {}", out.reject, r.fit_source);
            assert!(out.raw_arrivals.is_some() || r.fit_source != "raw picks");
            continue;
        };
        let acted: Vec<usize> = (0..CHANNELS).filter(|&c| a.repicked[c] || a.dropped[c]).collect();
        eprintln!("az {az} el {el}: shadowed {:?}, re-picked {:?}, dropped {:?}", (0..CHANNELS).filter(|&c| shadowed[c]).collect::<Vec<_>>(), (0..CHANNELS).filter(|&c| a.repicked[c]).collect::<Vec<_>>(), (0..CHANNELS).filter(|&c| a.dropped[c]).collect::<Vec<_>>());
        assert_eq!(out.raw_arrivals.is_some(), !acted.is_empty());
        let raw_valid = out.raw_arrivals.as_ref().map_or([false; CHANNELS], |r| r.valid);
        assert_eq!(r.fit_source, "picks");
        for ch in &r.channels {
            let c = ch.channel;
            assert_eq!((ch.repicked, ch.dropped), (a.repicked[c], a.dropped[c]));
            assert_ne!(ch.flag, Flag::Bad, "az {az} el {el}: kept pick on ch {c} {:?}", ch.pick_us);
            if acted.contains(&c) {
                // Before the validation the pick was elsewhere (the echo), or
                // the channel had none (pair closure); a re-pick is on the prediction.
                eprintln!("   ch {c}: raw {:?} us, now {:?}", ch.raw_us, ch.pick_us);
                assert_eq!(ch.raw_us.is_some(), raw_valid[c]);
                if let Some(raw) = ch.raw_us {
                    assert!(raw.abs() > 10.0, "ch {c}: raw pick only {raw:.1} us off");
                }
                if ch.repicked {
                    assert!(ch.pick_us.unwrap().abs() < 15.0, "ch {c}: re-pick {:?}", ch.pick_us);
                } else {
                    assert!(ch.pick_us.is_none());
                }
            } else {
                assert!(ch.raw_us.is_none());
            }
        }
        changed += acted.len();
        let pl = payload(r, &scene.geom);
        assert_eq!(pl.ch.iter().filter(|c| c.repicked || c.dropped).count(), acted.len());
    }
    eprintln!("{changed} channels re-picked or dropped; {shadowed_n} shadowed");
    assert!(changed >= 3, "the scenario should make the validation act ({changed} channels)");
}
