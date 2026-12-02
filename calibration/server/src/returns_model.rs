//! Pieces of the Returns mode shared by the server (`returns.rs`) and the
//! offline `pacal-returns` CLI (included there with `#[path]`): the array
//! model (nominal geometry, or the calibration saved in a session's
//! `result.json`), and the direction and arrivals JSON of `probe_result`.
//!
//! `result.json` is read as loose JSON (`solution.mics[].channel`,
//! `position_mm`, `delay_us`; `solution.model_sigma_us`, `sigma_us`) so that
//! additions to the solver's structs do not break it. The models are the ones
//! a calibration session builds (`pacal_core::session::array_model`): same
//! model sigma, so a probe's pick validation and cones match a call's.

use pacal_core::direction::ArrayModel;
use pacal_core::geometry::{sound_speed_mm_per_us, Geometry};
use pacal_core::returns::ProbeOutcome;
use pacal_core::session;
use pacal_core::CHANNELS;
use std::path::Path;

/// Positions, delays and model sigma of a saved calibration.
#[derive(Clone, Debug)]
pub struct SavedCalibration {
    pub session: String,
    pub pos_mm: [[f64; 3]; CHANNELS],
    pub delay_us: [f64; CHANNELS],
    pub model_sigma_us: f64,
}

pub fn from_result_json(session_id: &str, v: &serde_json::Value) -> Option<SavedCalibration> {
    let sol = v.get("solution")?;
    let mut pos = [[f64::NAN; 3]; CHANNELS];
    let mut delay = [f64::NAN; CHANNELS];
    for m in sol.get("mics")?.as_array()? {
        let c = m.get("channel")?.as_u64()? as usize;
        if c >= CHANNELS {
            return None;
        }
        let p = m.get("position_mm")?.as_array()?;
        for k in 0..3 {
            pos[c][k] = p.get(k)?.as_f64()?;
        }
        delay[c] = m.get("delay_us")?.as_f64()?;
    }
    if pos.iter().flatten().chain(delay.iter()).any(|x| !x.is_finite()) {
        return None;
    }
    let model_sigma = sol.get("model_sigma_us").and_then(|x| x.as_f64()).unwrap_or(1.0);
    let obs_sigma = sol.get("sigma_us").and_then(|x| x.as_f64()).unwrap_or(0.0);
    Some(SavedCalibration { session: session_id.to_string(), pos_mm: pos, delay_us: delay, model_sigma_us: session::calibrated_model_sigma_us(model_sigma, obs_sigma) })
}

pub fn load_result(dir: &Path) -> Option<SavedCalibration> {
    let v: serde_json::Value = serde_json::from_slice(&std::fs::read(dir.join("result.json")).ok()?).ok()?;
    let id = dir.file_name().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
    from_result_json(&id, &v)
}

/// The most recent session (ids sort by start time) with a usable result.json.
pub fn latest_saved(sessions_dir: &Path) -> Option<SavedCalibration> {
    let mut ids: Vec<_> = std::fs::read_dir(sessions_dir).ok()?.flatten().map(|e| e.path()).filter(|p| p.join("result.json").is_file()).collect();
    ids.sort();
    ids.iter().rev().find_map(|p| load_result(p))
}

pub fn nominal_model(geom: &Geometry, temp_c: f64) -> ArrayModel {
    session::array_model(geom, sound_speed_mm_per_us(temp_c), None)
}

pub fn calibrated_model(cal: &SavedCalibration, temp_c: f64) -> ArrayModel {
    ArrayModel { pos_mm: cal.pos_mm, delay_us: cal.delay_us, c_mm_per_us: sound_speed_mm_per_us(temp_c), model_sigma_us: cal.model_sigma_us, calibrated: true }
}

/// The direction as sent to the phone (without the probability map).
pub fn direction_json(out: &ProbeOutcome) -> Option<serde_json::Value> {
    out.direction().map(|d| {
        let mut v = serde_json::to_value(d).unwrap_or_default();
        if let Some(o) = v.as_object_mut() {
            o.remove("map");
        }
        v
    })
}

/// Arrival summary sent to the phone: quality numbers and what the geometric
/// validation did (`repicked`, `dropped`: per channel).
pub fn arrivals_json(out: &ProbeOutcome) -> Option<serde_json::Value> {
    out.arrivals().map(|a| {
        serde_json::json!({
            "pair_sigma_us": a.pair_sigma_us, "gating_shift_us": a.gating_shift_us, "mean_coherence": a.mean_coherence, "inlier_pairs": a.inlier_pairs, "valid": a.valid,
            "repicked": a.repicked, "dropped": a.dropped, "fit_rms_us": a.fit_rms_us, "fit_chi2_dof": a.fit_chi2_dof,
        })
    })
}
