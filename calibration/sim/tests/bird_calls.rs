//! The bird-like test calls (narrowband: 5-7 kHz sweep, 6 kHz sibilant with
//! FM, 2-3.5 kHz thrush whistle) through the calibration's per-call
//! processing: they are realistic, not good calibration calls, so the point
//! is honest cones or rejections. Narrowband picks can slip whole carrier
//! cycles consistently (a side lobe, the mirror below the array) and an echo
//! within one pulse width (0.5-0.7 ms) cannot be gated off; the validation
//! is anchored on envelope peaks and the arrival sigma includes 0.025 pulse
//! widths (`tdoa::narrowband_sigma_us`), so the live 95 % cones cover the
//! truth (here at least 80 % of the accepted calls, table 11 cm under the
//! array, as in the default simulated room), while the wideband calls keep
//! their behaviour.

use pacal_core::signals::CallSpec;
use pacal_core::tdoa;
use pacal_sim::eval::{run_trial, EvalConfig};

#[test]
fn narrowband_cones_are_honest() {
    for name in ["bird", "sibilant", "thrush"] {
        let call = CallSpec::preset(name).unwrap();
        assert!(tdoa::is_narrowband(call.band()), "{name}");
        let r = run_trial(&EvalConfig { calls: 24, seed: 5, call, no_solve: true, ..EvalConfig::default() });
        eprintln!(
            "{name}: accepted {} of {} (rejected {}), cone95 covers {:.0} %, median cone {:.1} deg, {} calls > 10 deg off, wrong picks {}/{}",
            r.detected, r.calls, r.rejected, 100.0 * r.cone95_coverage_live, r.cone95_median_live_deg, r.live_dir_err_over_10deg, r.wrong_picks, r.arrivals_checked
        );
        assert!(r.detected + r.rejected >= 20, "{name}: {} detected", r.detected);
        assert!(r.cone95_coverage_live >= 0.8, "{name}: coverage {}", r.cone95_coverage_live);
    }
    for name in ["chirp", "wide", "low", "noise", "motion90"] {
        assert!(!tdoa::is_narrowband(CallSpec::preset(name).unwrap().band()), "{name}");
    }
    assert!((tdoa::narrowband_sigma_us((5000.0, 7000.0)) - 12.5).abs() < 1e-9);
}
