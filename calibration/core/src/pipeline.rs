//! One call, end to end: matched-filter detection in a search window, then
//! GCC-PHAT arrivals on the detected segment. Shared by the server (live) and
//! the simulator (offline evaluation).

use crate::direction::ArrayModel;
use crate::dsp::{matched_filter, median};
use crate::signals::CallSpec;
use crate::tdoa::{self, Arrivals, TdoaConfig};
use pacal_proto::CHANNELS;
use rustfft::FftPlanner;
use serde::{Deserialize, Serialize};

/// Detection threshold: summed matched-filter power peak over median, dB.
pub const MIN_SNR_DB: f64 = 13.0;
/// Per-channel threshold for using a channel.
pub const MIN_CHANNEL_SNR_DB: f64 = 8.0;
/// Margin around the call in the GCC segment, seconds.
pub const SEGMENT_MARGIN_S: f64 = 0.004;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CallAnalysis {
    /// Absolute stream frame at which the call starts (sub-sample).
    pub start_frame: f64,
    pub snr_db: f64,
    pub channel_snr_db: Vec<f64>,
    pub level_dbfs: [f64; CHANNELS],
    pub clipped: [bool; CHANNELS],
    pub arrivals: Option<Arrivals>,
    pub reject: Option<String>,
}

/// `chans[c]`: samples (i16 units) of channel c starting at absolute frame
/// `first_frame`. `exclude[c]`: channels to ignore (e.g. configured dead).
/// `model`: the current array model (nominal before the first solve), used
/// to validate the arrival picks.
pub fn analyze(
    planner: &mut FftPlanner<f64>,
    chans: &[Vec<f64>],
    first_frame: f64,
    fs: f64,
    call: &CallSpec,
    model: &ArrayModel,
    exclude: [bool; CHANNELS],
) -> Option<CallAnalysis> {
    analyze_with(planner, chans, first_frame, fs, call, model, exclude, &TdoaConfig::default())
}

#[allow(clippy::too_many_arguments)]
pub fn analyze_with(
    planner: &mut FftPlanner<f64>,
    chans: &[Vec<f64>],
    first_frame: f64,
    fs: f64,
    call: &CallSpec,
    model: &ArrayModel,
    exclude: [bool; CHANNELS],
    cfg: &TdoaConfig,
) -> Option<CallAnalysis> {
    let template = call.synth(fs);
    // High-pass/DC removal happens implicitly: the matched filter and GCC are band-limited.
    let mp = matched_filter(planner, chans, &template, fs, call.band())?;
    let mut out = CallAnalysis {
        start_frame: first_frame + mp.start,
        snr_db: mp.snr_db,
        channel_snr_db: mp.channel_snr_db.clone(),
        level_dbfs: [f64::NEG_INFINITY; CHANNELS],
        clipped: [false; CHANNELS],
        arrivals: None,
        reject: None,
    };
    if mp.snr_db < MIN_SNR_DB {
        out.reject = Some(format!("no call found (peak {:.1} dB above noise, need {MIN_SNR_DB})", mp.snr_db));
        return Some(out);
    }
    let margin = (SEGMENT_MARGIN_S * fs) as isize;
    let s0 = (mp.start.floor() as isize - margin).max(0) as usize;
    let s1 = ((mp.start.ceil() as isize) + template.len() as isize + margin).min(chans[0].len() as isize) as usize;
    if s1 <= s0 + template.len() / 2 {
        out.reject = Some("call too close to the edge of the received audio".into());
        return Some(out);
    }
    let mut seg: Vec<Vec<f64>> = Vec::with_capacity(CHANNELS);
    let mut usable = [true; CHANNELS];
    for c in 0..CHANNELS {
        let x = &chans[c][s0..s1];
        let mean = x.iter().sum::<f64>() / x.len() as f64;
        let rms = (x.iter().map(|v| (v - mean).powi(2)).sum::<f64>() / x.len() as f64).sqrt();
        out.level_dbfs[c] = 20.0 * (rms.max(1e-3) / 32768.0).log10();
        let clipped = x.iter().filter(|v| v.abs() >= 32_700.0).count();
        out.clipped[c] = clipped as f64 > 0.002 * x.len() as f64;
        usable[c] = !exclude[c] && !out.clipped[c] && mp.channel_snr_db[c] >= MIN_CHANNEL_SNR_DB;
        seg.push(x.iter().map(|v| v - mean).collect());
    }
    // A channel far quieter than the others (dead mic, unpopulated slot) is unusable.
    let med_level = median(&out.level_dbfs.to_vec());
    for c in 0..CHANNELS {
        if out.level_dbfs[c] < med_level - 20.0 {
            usable[c] = false;
        }
    }
    match tdoa::estimate(planner, &seg, usable, fs, &template, call.band(), model, cfg) {
        Ok(a) => out.arrivals = Some(a),
        Err(e) => out.reject = Some(e.to_string()),
    }
    if out.clipped.iter().filter(|&&c| c).count() >= 3 {
        out.reject.get_or_insert_with(|| "clipping: phone too loud or too close".into());
    }
    Some(out)
}
