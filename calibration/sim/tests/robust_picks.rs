//! Arrival picking under hard acoustics, end to end through the simulator
//! (render -> firmware decimator -> detection -> arrivals -> validation ->
//! direction), checked against the simulated truth:
//!
//! * a wrong pick (an arrival more than 20 us from the truth) must be
//!   corrected or its channel dropped, or the call rejected;
//! * the live 95% cone (nominal array model, as before the first solve)
//!   must contain the true direction in about 95% of accepted calls,
//!   without blowing the cones up.

use pacal_sim::eval::{run_trial, EvalConfig, EvalResult};
use pacal_sim::synth::{Room, Shadow};

fn picks(cfg: EvalConfig) -> EvalResult {
    let r = run_trial(&EvalConfig { no_solve: true, ..cfg });
    eprintln!(
        "accepted {} rejected {} ({:?}); wrong {}/{} (median |err| {:.2} us); shadowed right/dropped/wrong {}/{}/{}; cone95 covers {:.0}% (median {:.1} deg); {:.0} ms/call; shifts {:.2}/{:.2} us",
        r.detected,
        r.rejected,
        r.reject_reasons,
        r.wrong_picks,
        r.arrivals_checked,
        r.arrival_err_median_us,
        r.shadowed_right,
        r.shadowed_dropped,
        r.shadowed_wrong,
        100.0 * r.cone95_coverage_live,
        r.cone95_median_live_deg,
        r.ms_per_call,
        r.median_gating_shift_us,
        r.median_layer_shift_us
    );
    r
}

/// The live 95% cone must contain the truth in about 95% of accepted calls
/// (>= `min_cover` over 30-40 calls), without blowing the cones up, and at
/// most `far` accepted calls may be more than 10 deg off outside their cone.
fn honest_cones(r: &EvalResult, min_cover: f64, far: usize) {
    assert!(r.cone95_coverage_live >= min_cover, "cone95 covers only {:.0}%: {:?}", 100.0 * r.cone95_coverage_live, r.uncovered);
    assert!(r.cone95_median_live_deg < 10.0, "cones too wide: median {:.1} deg", r.cone95_median_live_deg);
    let n_far = r.uncovered.iter().filter(|u| u.0 > 10.0).count();
    assert!(n_far <= far, "calls more than 10 deg off outside their cone: {:?}", r.uncovered);
}

fn shadow(prob: f64) -> Option<Shadow> {
    // On 1-3 channels the direct sound is attenuated 10 dB and a local echo
    // 3x stronger follows 60-400 us later: the echo beats the direct peak.
    Some(Shadow { prob, max_channels: 3, direct_gain: 0.3, echo_gain: 1.0, delay_us: (60.0, 400.0) })
}

#[test]
fn echo_beating_the_direct_peak_on_1_to_3_channels() {
    let r = picks(EvalConfig { calls: 40, seed: 21, room: Room { table_z_mm: Some(-400.0), wall_x_mm: None, ..Room::default() }, shadow: shadow(1.0), ..Default::default() });
    let shadowed = r.shadowed_right + r.shadowed_dropped + r.shadowed_wrong;
    assert!(shadowed >= 40, "scenario did not shadow enough channels ({shadowed})");
    assert!(r.shadowed_wrong * 20 <= shadowed, "{} of {shadowed} shadowed channels kept a wrong pick", r.shadowed_wrong);
    assert!(r.wrong_picks * 50 <= r.arrivals_checked, "{} wrong picks of {}", r.wrong_picks, r.arrivals_checked);
    assert!(r.detected >= 30, "only {} of 40 calls accepted", r.detected);
    // Every call has 1-3 shadowed channels here; with 6 channels left, two
    // consistent wrong picks can occasionally fit a wrong source (1 call).
    honest_cones(&r, 0.8, 1);
}

#[test]
fn reverberant_room_with_shadowing() {
    let r = picks(EvalConfig { calls: 40, seed: 22, room: Room::reverberant(Some(-400.0), 0.5), shadow: shadow(0.5), ..Default::default() });
    assert!(r.wrong_picks * 50 <= r.arrivals_checked, "{} wrong picks of {}", r.wrong_picks, r.arrivals_checked);
    assert!(r.detected >= 32, "only {} of 40 calls accepted", r.detected);
    honest_cones(&r, 0.85, 0);
}

#[test]
fn hard_surface_10cm_under_the_ports_in_a_reverberant_room() {
    let r = picks(EvalConfig { calls: 40, seed: 23, room: Room::reverberant(Some(-100.0), 0.7), ..Default::default() });
    // The echo overlaps the direct pulse at low elevations and biases a few
    // arrivals by ~20 us (no cycle slips): the reflections check must see
    // the surface, at the right height.
    assert!(r.wrong_picks * 33 <= r.arrivals_checked, "{} wrong picks of {}", r.wrong_picks, r.arrivals_checked);
    assert!(r.surface_echo_median >= pacal_core::coverage::SURFACE_ECHO_LIMIT, "surface echo {}", r.surface_echo_median);
    assert!((r.surface_echo_h_mm - 100.0).abs() <= 25.0, "surface height {} mm", r.surface_echo_h_mm);
    assert!(r.detected >= 34, "only {} of 40 calls accepted", r.detected);
    // The echo shifts all channels alike on a few calls (a consistent but
    // wrong wavefront that geometry cannot see): that is what the
    // reflections check above is for.
    honest_cones(&r, 0.85, 3);
}

#[test]
fn surface_echo_detector_is_quiet_without_a_close_surface() {
    let r = picks(EvalConfig { calls: 30, seed: 27, room: Room { table_z_mm: Some(-400.0), ..Room::default() }, ..Default::default() });
    assert!(r.surface_echo_median < 0.5 * pacal_core::coverage::SURFACE_ECHO_LIMIT, "surface echo {}", r.surface_echo_median);
}

#[test]
fn partly_absorbing_surface_10cm_under_the_ports() {
    let mut room = Room::reverberant(Some(-100.0), 0.5);
    room.table_lowpass_hz = Some(2500.0);
    let r = picks(EvalConfig { calls: 40, seed: 24, room, ..Default::default() });
    assert!(r.wrong_picks * 50 <= r.arrivals_checked, "{} wrong picks of {}", r.wrong_picks, r.arrivals_checked);
    assert!((r.surface_echo_h_mm - 100.0).abs() <= 30.0, "surface height {} mm", r.surface_echo_h_mm);
    assert!(r.detected >= 34, "only {} of 40 calls accepted", r.detected);
    honest_cones(&r, 0.85, 0);
}

#[test]
fn clean_room_calibrates_as_before() {
    let r = run_trial(&EvalConfig { calls: 30, seed: 25, room: Room { table_z_mm: Some(-400.0), ..Room::default() }, ..Default::default() });
    eprintln!("{r:?}");
    assert!(r.solved);
    assert_eq!(r.rejected, 0, "{:?}", r.reject_reasons);
    assert_eq!(r.wrong_picks, 0);
    assert!(r.pos_rms_err_mm < 0.03, "position error {} mm", r.pos_rms_err_mm);
    assert!(r.delay_rms_err_us < 0.15, "delay error {} us", r.delay_rms_err_us);
    assert!(r.within_95 >= 0.9, "{}", r.within_95);
    honest_cones(&r, 0.85, 0);
}

#[test]
fn sources_below_the_array_plane_are_used() {
    // The array tilted on its support for part of the run: 30% of the calls
    // come from -60..0 deg in the array frame.
    let r = run_trial(&EvalConfig { calls: 40, seed: 26, room: Room { table_z_mm: None, ..Room::default() }, below_frac: 0.3, ..Default::default() });
    eprintln!("{r:?}");
    assert!(r.solved);
    assert!(r.below_used >= 6, "only {} below-horizon calls accepted", r.below_used);
    assert_eq!(r.rejected, 0, "{:?}", r.reject_reasons);
    assert!(r.pos_rms_err_mm < 0.03, "position error {} mm", r.pos_rms_err_mm);
    honest_cones(&r, 0.85, 0);
}
