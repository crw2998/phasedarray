//! Calibration result export: JSON (everything) and CSV in the column layout
//! of `calibration-registration-template.csv` plus the calibrated values.

use crate::coverage::Coverage;
use crate::solver::Solution;
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CalibrationResult {
    pub format: String,
    pub session_id: String,
    pub created_utc: String,
    pub temperature_c: f64,
    pub sound_speed_m_s: f64,
    pub geometry_source: String,
    pub frame: String,
    pub gauge: String,
    pub n_calls_detected: usize,
    pub solution: Solution,
    pub coverage: Coverage,
    pub notes: Vec<String>,
}

pub fn to_csv(r: &CalibrationResult) -> String {
    let mut s = String::from(
        "station,controller_port,module_serial,assembly_id,calibration_profile_id,temperature_C,notes,\
stream_channel,nominal_x_mm,nominal_y_mm,nominal_z_mm,port_x_mm,port_y_mm,port_z_mm,dx_mm,dy_mm,dz_mm,\
sigma_x_mm,sigma_y_mm,sigma_z_mm,delay_us,sigma_delay_us,residual_rms_us\n",
    );
    let mut mics = r.solution.mics.clone();
    mics.sort_by_key(|m| m.station);
    for m in &mics {
        let mut notes = Vec::new();
        if m.prior_dominated {
            notes.push("prior-dominated: more call directions needed");
        }
        let notes = notes.join("; ");
        s.push_str(&format!(
            "{},{},,,{},{:.1},{},{},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.3},{:.2},{:.2},{:.2}\n",
            m.station,
            m.port,
            r.session_id,
            r.temperature_c,
            notes,
            m.channel,
            m.nominal_mm[0],
            m.nominal_mm[1],
            m.nominal_mm[2],
            m.position_mm[0],
            m.position_mm[1],
            m.position_mm[2],
            m.delta_mm[0],
            m.delta_mm[1],
            m.delta_mm[2],
            m.sigma_mm[0],
            m.sigma_mm[1],
            m.sigma_mm[2],
            m.delay_us,
            m.sigma_delay_us,
            m.residual_rms_us
        ));
    }
    s
}
