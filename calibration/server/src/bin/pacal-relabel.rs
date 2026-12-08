//! pacal-relabel: label a recorded dataset again with another calibration
//! (e.g. one made after the dataset), from the samples' stored audio and
//! emission frames, with the same `pacal_core::dataset::record` the server
//! ran at capture time.
//!
//!   pacal-relabel <dataset-dir> --calibration <session-dir> [--moved-deg 1]
//!                 [--write --backup <dir>]
//!
//! Without `--write` nothing is written: for every sample it first re-derives
//! the stored label from the array model saved in the sample's own
//! input.json (a check that the replay is exact), then labels it with the
//! calibration in `<session-dir>/result.json` (the model a probe would get:
//! its positions, delays and model sigma, the sample's air temperature) and
//! prints how far each label moves, the chirps' agreement and any flag
//! change. With `--write` it copies every sample's input.json and
//! labels.json (and index.jsonl) to `<dir>/` first, then rewrites them and
//! index.jsonl; audio.pcm is never touched. Restart the server afterwards
//! (its dataset screen keeps the summaries in memory).

#[path = "../returns_model.rs"]
#[allow(dead_code)]
mod returns_model;

use pacal_core::dataset::{self as ds, Flag, Label, Stored};
use pacal_core::direction::ArrayModel;
use pacal_core::geometry::{angle_between_deg, sound_speed_mm_per_us, unit_from_az_el};
use pacal_core::CHANNELS;
use std::path::{Path, PathBuf};

fn usage() -> ! {
    eprintln!("usage: pacal-relabel <dataset-dir> --calibration <session-dir> [--moved-deg 1] [--write --backup <dir>]");
    std::process::exit(2)
}

/// The array model a sample was labelled with, from its input.json.
fn stored_model(st: &Stored) -> ArrayModel {
    let g = &st.input.geometry;
    let mut pos = [[0.0; 3]; CHANNELS];
    let mut delay = [0.0; CHANNELS];
    for c in 0..CHANNELS {
        pos[c] = g.mics_mm[c];
        delay[c] = g.delays_us[c];
    }
    ArrayModel { pos_mm: pos, delay_us: delay, c_mm_per_us: sound_speed_mm_per_us(st.input.temp_c.unwrap_or(21.0)), model_sigma_us: g.model_sigma_us, calibrated: g.source != "nominal" }
}

fn dir_of(l: &Label) -> Option<[f64; 3]> {
    Some(unit_from_az_el(l.az_deg?, l.el_deg?))
}

fn shift(a: &Label, b: &Label) -> Option<f64> {
    Some(angle_between_deg(dir_of(a)?, dir_of(b)?))
}

fn pct(v: &mut [f64], q: f64) -> f64 {
    if v.is_empty() {
        return f64::NAN;
    }
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    v[((q / 100.0) * (v.len() - 1) as f64).round() as usize]
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut dataset: Option<PathBuf> = None;
    let (mut cal_dir, mut backup): (Option<PathBuf>, Option<PathBuf>) = (None, None);
    let (mut moved_deg, mut write) = (1.0, false);
    let mut i = 0;
    while i < args.len() {
        let next = |i: usize| args.get(i + 1).cloned().unwrap_or_else(|| usage());
        match args[i].as_str() {
            "--calibration" => (cal_dir, i) = (Some(next(i).into()), i + 1),
            "--backup" => (backup, i) = (Some(next(i).into()), i + 1),
            "--moved-deg" => (moved_deg, i) = (next(i).parse().unwrap_or_else(|_| usage()), i + 1),
            "--write" => write = true,
            a if !a.starts_with("--") && dataset.is_none() => dataset = Some(a.into()),
            _ => usage(),
        }
        i += 1;
    }
    let (Some(dataset), Some(cal_dir)) = (dataset, cal_dir) else { usage() };
    if write && backup.is_none() {
        eprintln!("--write needs --backup <dir> (outside the dataset directory)");
        std::process::exit(2);
    }
    let cal = returns_model::load_result(&cal_dir).unwrap_or_else(|| {
        eprintln!("{}: no usable result.json", cal_dir.display());
        std::process::exit(1)
    });
    let version = format!("pacal-relabel {}", env!("CARGO_PKG_VERSION"));
    let ids = ds::list_samples(&dataset);
    println!("{}: {} samples; new calibration {}; moved threshold {moved_deg} deg", dataset.display(), ids.len(), cal.session);
    println!("| sample | was | now | label moved deg | agreement deg was -> now | replay check deg |");
    println!("|---|---|---|---|---|---|");
    let mut planner = rustfft::FftPlanner::new();
    let (mut shifts, mut replay_err) = (Vec::new(), Vec::new());
    let (mut flag_changes, mut replay_flag_mismatch) = (Vec::new(), 0);
    // Label-free check of the two models: the direction fits' timing
    // residuals (accepted chirps), and the signed label change.
    let (mut res_old, mut res_new, mut d_el, mut d_az) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    let (mut range_old, mut range_new) = (Vec::new(), Vec::new());
    let mut out = Vec::new();
    for id in &ids {
        let sdir = dataset.join(ds::SAMPLES_DIR).join(id);
        let st = match ds::load_stored(&sdir) {
            Ok(s) => s,
            Err(e) => {
                eprintln!("{id}: skipped: {e}");
                continue;
            }
        };
        let old = &st.labels.label;
        // Replay with the stored model: must give the stored label.
        let again = ds::relabel(&mut planner, &st, stored_model(&st), Some(st.labels.versions.calibration.clone()), moved_deg, String::new());
        let rerr = shift(old, &again.labels.label);
        if let Some(e) = rerr {
            replay_err.push(e);
        }
        if again.labels.label.flag != old.flag {
            replay_flag_mismatch += 1;
        }
        let model = returns_model::calibrated_model(&cal, st.input.temp_c.unwrap_or(21.0));
        let server = format!("{}; relabelled by {version} with {}", st.labels.versions.server, cal.session);
        let rec = ds::relabel(&mut planner, &st, model, Some(cal.session.clone()), moved_deg, server);
        let new = &rec.labels.label;
        let sh = shift(old, new);
        res_old.extend(chirp_residuals(&mut planner, &st, &stored_model(&st)));
        res_new.extend(chirp_residuals(&mut planner, &st, &returns_model::calibrated_model(&cal, st.input.temp_c.unwrap_or(21.0))));
        let cen = rec.input.geometry.mics_mm.iter().fold([0.0; 3], |a, m| [a[0] + m[0] / 8.0, a[1] + m[1] / 8.0, a[2] + m[2] / 8.0]);
        let dist = |s: [f64; 3]| ((s[0] - cen[0]).powi(2) + (s[1] - cen[1]).powi(2) + (s[2] - cen[2]).powi(2)).sqrt() / 1000.0;
        if let (Some(a), Some(b)) = (old.source_mm, new.source_mm) {
            range_old.push(dist(a));
            range_new.push(dist(b));
        }
        if let (Some(a0), Some(e0), Some(a1), Some(e1)) = (old.az_deg, old.el_deg, new.az_deg, new.el_deg) {
            d_el.push(e1 - e0);
            d_az.push(((a1 - a0 + 540.0) % 360.0 - 180.0) * e0.to_radians().cos());
        }
        if let Some(x) = sh {
            shifts.push(x);
        }
        if new.flag != old.flag {
            flag_changes.push(format!("{id}: {:?} -> {:?}", old.flag, new.flag));
        }
        let f = |x: Option<f64>, d: usize| x.map_or("-".to_string(), |v| format!("{v:.d$}"));
        println!("| {id} | {:?} | {:?} | {} | {} -> {} | {} |", old.flag, new.flag, f(sh, 2), f(old.agreement_deg, 2), f(new.agreement_deg, 2), f(rerr, 4));
        out.push(rec);
    }
    let n_ok_new = out.iter().zip(&ids).filter(|(r, _)| r.labels.label.flag == Flag::Ok).count();
    println!();
    println!("replay with the stored models: max label difference {:.5} deg, {} flag mismatches (should be ~0 and 0)", replay_err.iter().cloned().fold(0.0, f64::max), replay_flag_mismatch);
    println!("label moved by the new calibration: median {:.2} deg, p90 {:.2} deg, max {:.2} deg ({} labels)", pct(&mut shifts.clone(), 50.0), pct(&mut shifts.clone(), 90.0), pct(&mut shifts, 100.0), replay_err.len());
    let mean = |v: &[f64]| v.iter().sum::<f64>() / v.len().max(1) as f64;
    println!("signed change (new - old): elevation mean {:+.2} deg (median {:+.2}), azimuth x cos(el) mean {:+.2} deg", mean(&d_el), pct(&mut d_el.clone(), 50.0), mean(&d_az));
    println!("chirp direction-fit residual rms: stored model median {:.2} us (p90 {:.2}, {} chirps); new calibration median {:.2} us (p90 {:.2}, {} chirps)", pct(&mut res_old.clone(), 50.0), pct(&mut res_old.clone(), 90.0), res_old.len(), pct(&mut res_new.clone(), 50.0), pct(&mut res_new.clone(), 90.0), res_new.len());
    println!("label range: stored median {:.2} m (p25 {:.2}, p75 {:.2}); new median {:.2} m (p25 {:.2}, p75 {:.2})", pct(&mut range_old.clone(), 50.0), pct(&mut range_old.clone(), 25.0), pct(&mut range_old.clone(), 75.0), pct(&mut range_new.clone(), 50.0), pct(&mut range_new.clone(), 25.0), pct(&mut range_new.clone(), 75.0));
    println!("flags with the new calibration: {n_ok_new} ok of {}; {} changed{}", out.len(), flag_changes.len(), if flag_changes.is_empty() { String::new() } else { format!(": {}", flag_changes.join(", ")) });
    if !write {
        println!("dry run: nothing written (--write --backup <dir> to rewrite input.json, labels.json and index.jsonl)");
        return;
    }
    let backup = backup.unwrap();
    for rec in &out {
        let id = &rec.labels.sample_id;
        let (src, dst) = (dataset.join(ds::SAMPLES_DIR).join(id), backup.join(ds::SAMPLES_DIR).join(id));
        std::fs::create_dir_all(&dst).expect("backup dir");
        for f in ["input.json", "labels.json"] {
            std::fs::copy(src.join(f), dst.join(f)).unwrap_or_else(|e| panic!("backup {id}/{f}: {e}"));
        }
    }
    copy_if(&dataset.join(ds::INDEX_FILE), &backup.join(ds::INDEX_FILE));
    for rec in &out {
        ds::rewrite_labels(&dataset, rec).unwrap_or_else(|e| panic!("{}: {e}", rec.labels.sample_id));
    }
    ds::rewrite_index(&dataset).expect("index.jsonl");
    println!("written: {} samples relabelled with {}; the old files are in {}", out.len(), cal.session, backup.display());
}

/// Residual rms (us) of each accepted reference chirp's direction fit with `model`
/// (the chirp windows `record` uses).
fn chirp_residuals(planner: &mut rustfft::FftPlanner<f64>, st: &Stored, model: &ArrayModel) -> Vec<f64> {
    use pacal_core::session;
    let fs = st.input.fs as f64;
    let frames = st.chans[0].len();
    let chirp = ds::reference_chirp();
    let mut out = Vec::new();
    for r in &st.labels.refs {
        let lo = (r.emit_frame - session::WINDOW_BEFORE_S * fs).floor().max(0.0) as usize;
        let hi = ((r.emit_frame + session::wide_window_after_s(&chirp) * fs).ceil().max(0.0) as usize).min(frames);
        if hi <= lo + 16 {
            continue;
        }
        let slice: Vec<Vec<f64>> = st.chans.iter().map(|c| c[lo..hi].to_vec()).collect();
        if let Some(o) = session::process_call(planner, &slice, lo as f64, fs, &chirp, model, None, false) {
            if let (true, Some(d)) = (o.ok, o.direction.as_ref()) {
                out.push(d.residual_rms_us);
            }
        }
    }
    out
}

fn copy_if(a: &Path, b: &Path) {
    if a.exists() {
        std::fs::copy(a, b).unwrap_or_else(|e| panic!("backup {}: {e}", a.display()));
    }
}
