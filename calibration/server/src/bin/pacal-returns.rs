//! pacal-returns: the Returns views of one recorded call, offline.
//!
//!   pacal-returns <session_dir> <call> [--out FILE] [--geometry session|nominal|FILE] [--temp C] [--full]
//!   pacal-returns <session_dir> list [--geometry ...]      one line per call (recomputed)
//!   pacal-returns --probe <data_dir/probes/ID.json> [--out FILE] [--full]
//!   pacal-returns <session_dir> motion [--fraction F] [--geometry ...] [--ok-only] [--out FILE]
//!   pacal-returns --probes <data_dir/probes> motion [--fraction F]
//!       Motion view (early vs late part of each call, pacal_core::motion) for
//!       every call of a session or every saved probe, without the views; one
//!       line per call and the null statistics (the phone was still during a
//!       call): mean and scatter of the early -> late difference, against
//!       the stated sigma, raw and after a leave-one-out stationary bias
//!       (the other calls within 25 deg, as the server does).
//!
//! --fraction F (0.1..0.5, default 1/3): share of the call in each part of the
//! motion analysis (all modes; single calls print the motion result too).
//!
//! <call> is an emit id (as in events.jsonl / detections.jsonl `emit_id`) or
//! `#N` for detection N. The session directory is only read. The search
//! window is cut exactly as the server does (emit time -0.15 .. +0.45 s + call,
//! via the device clock fitted from the packets' SNTP stamps), then the same
//! code as the server's probe path runs (`pacal_core::returns::analyze_probe`,
//! i.e. the calibration's per-call processing `pacal_core::session::process_call`
//! with the chosen array model, then the views).
//! Output JSON: `message` (the `probe_result` the phone would receive; its
//! `returns` field is the views' payload), `summary` (numbers to read),
//! `stored` (the session's own detection) and, with --full, `full` (all views
//! at full precision). tools/returns_render.mjs draws `message` to PNG.
//!
//! --geometry: `session` (default if the session has result.json: its
//! calibrated positions and delays), `nominal`, or a path to any result.json.

#[path = "../returns_model.rs"]
#[allow(dead_code)]
mod returns_model;

use pacal_core::direction::ArrayModel;
use pacal_core::geometry::Geometry;
use pacal_core::motion::{self, BiasSample, MotionEstimate};
use pacal_core::returns::{analyze_probe, motion_of, payload, Flag, ProbeOutcome, ReturnsConfig};
use pacal_core::session;
use pacal_core::signals::CallSpec;
use pacal_core::timebase::TimeBase;
use pacal_core::CHANNELS;
use rustfft::FftPlanner;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::{Path, PathBuf};

const WINDOW_BEFORE_S: f64 = 0.15;
const WINDOW_AFTER_S: f64 = 0.45;

fn die(m: &str) -> ! {
    eprintln!("pacal-returns: {m}");
    std::process::exit(2)
}

struct Args {
    pos: Vec<String>,
    opt: HashMap<String, String>,
}

fn args() -> Args {
    let v: Vec<String> = std::env::args().skip(1).collect();
    let (mut pos, mut opt) = (Vec::new(), HashMap::new());
    let mut i = 0;
    while i < v.len() {
        if let Some(k) = v[i].strip_prefix("--") {
            if i + 1 < v.len() && !v[i + 1].starts_with("--") && k != "full" && k != "ok-only" {
                opt.insert(k.to_string(), v[i + 1].clone());
                i += 2;
            } else {
                opt.insert(k.to_string(), "1".into());
                i += 1;
            }
        } else {
            pos.push(v[i].clone());
            i += 1;
        }
    }
    Args { pos, opt }
}

/// One capture epoch of the recorded stream.
struct Epoch {
    rate: u32,
    base: u64,
    /// Interleaved samples from `base`, zero-filled gaps.
    buf: Vec<i16>,
    gaps: Vec<(u64, u64)>,
    tb: TimeBase,
}

impl Epoch {
    fn end(&self) -> u64 {
        self.base + (self.buf.len() / CHANNELS) as u64
    }
    fn window(&self, f0: u64, f1: u64) -> Option<(Vec<Vec<f64>>, bool)> {
        if f0 < self.base || f1 > self.end() || f1 <= f0 {
            return None;
        }
        let off = (f0 - self.base) as usize;
        let n = (f1 - f0) as usize;
        let chans = (0..CHANNELS).map(|c| (0..n).map(|f| self.buf[(off + f) * CHANNELS + c] as f64).collect()).collect();
        Some((chans, self.gaps.iter().any(|g| g.0 < f1 && g.1 > f0)))
    }
}

fn read_audio(path: &Path) -> HashMap<(u32, u32), Epoch> {
    let bytes = std::fs::read(path).unwrap_or_else(|e| die(&format!("{}: {e}", path.display())));
    let mut out: HashMap<(u32, u32), Epoch> = HashMap::new();
    let mut b: &[u8] = &bytes;
    while !b.is_empty() {
        let (p, used) = match pacal_proto::packet::parse(b) {
            Ok(x) => x,
            Err(e) => {
                eprintln!("audio.pac: stopping at a bad packet ({e}), {} bytes left", b.len());
                break;
            }
        };
        b = &b[used..];
        let h = &p.header;
        let e = out.entry((h.boot_id, h.epoch)).or_insert_with(|| Epoch { rate: h.sample_rate, base: h.first_frame, buf: Vec::new(), gaps: Vec::new(), tb: TimeBase::new(h.sample_rate as f64, true) });
        let end = e.end();
        if h.first_frame < end {
            continue; // duplicate
        }
        if h.first_frame > end {
            e.gaps.push((end, h.first_frame));
            e.buf.extend(std::iter::repeat(0i16).take((h.first_frame - end) as usize * CHANNELS));
        }
        e.buf.extend_from_slice(&p.samples);
        if h.synced() && h.unix_us > 0 {
            e.tb.add(h.first_frame + h.frames as u64, h.unix_us as f64);
        }
    }
    out
}

fn read_jsonl(path: &Path) -> Vec<Value> {
    std::fs::read_to_string(path).unwrap_or_default().lines().filter_map(|l| serde_json::from_str(l).ok()).collect()
}

fn model_for(opt: &HashMap<String, String>, session: Option<&Path>, temp_c: f64, geom: &Geometry) -> (ArrayModel, String) {
    let choice = opt.get("geometry").map(String::as_str).unwrap_or("session");
    let load = |p: &Path| returns_model::load_result(p);
    match choice {
        "nominal" => (returns_model::nominal_model(geom, temp_c), "nominal (CAD)".into()),
        "session" => match session.and_then(load) {
            Some(cal) => (returns_model::calibrated_model(&cal, temp_c), format!("calibration of session {}", cal.session)),
            None => (returns_model::nominal_model(geom, temp_c), "nominal (CAD; session has no result.json)".into()),
        },
        path => {
            let p = PathBuf::from(path);
            let dir = if p.is_dir() { p.clone() } else { p.parent().map(Path::to_path_buf).unwrap_or_default() };
            match load(&dir) {
                Some(cal) => (returns_model::calibrated_model(&cal, temp_c), format!("calibration of session {}", cal.session)),
                None => die(&format!("no usable result.json in {}", dir.display())),
            }
        }
    }
}

fn summary(out: &ProbeOutcome, geom: &Geometry) -> Value {
    let Some(r) = &out.returns else { return json!({"error": out.reject}) };
    let port = |c: usize| format!("{}/S{}", geom.mics[c].port, geom.mics[c].station);
    let chans: Vec<Value> = r
        .channels
        .iter()
        .map(|c| {
            json!({
                "ch": port(c.channel),
                "used": c.used,
                "snr_db": (c.snr_db * 10.0).round() / 10.0,
                "pick_minus_pred_us": c.pick_us.map(|x| (x * 10.0).round() / 10.0),
                "flag": c.flag,
                "repicked": c.repicked,
                "dropped": c.dropped,
                "raw_minus_pred_us": c.raw_us.map(|x| (x * 10.0).round() / 10.0),
                "pipeline_res_us": c.pipeline_res_us.map(|x| (x * 10.0).round() / 10.0),
                "env_minus_pred_us": c.env_us.map(|x| (x * 10.0).round() / 10.0),
                "direct_db_plain": (c.direct_db[0] * 10.0).round() / 10.0,
                "top_peaks_plain": c.peaks[0].iter().take(3).map(|p| format!("{:+.0} us {:.1} dB", p.t_us, p.db - c.direct_db[0])).collect::<Vec<_>>(),
                "top_peaks_phat": c.peaks[1].iter().take(3).map(|p| format!("{:+.0} us {:.1} dB", p.t_us, p.db - c.direct_db[1])).collect::<Vec<_>>(),
                "band_spread_us": c.band_spread_us.map(|x| x.round()),
                "band_spread_rel_us": c.band_spread_rel_us.map(|x| x.round()),
                "band_arrivals_us": c.band_arrival_us.iter().map(|x| x.map(|v| v.round())).collect::<Vec<_>>(),
            })
        })
        .collect();
    let fit = |f: &pacal_core::returns::SourceFit| json!({"az": (f.az_deg * 10.0).round() / 10.0, "el": (f.el_deg * 10.0).round() / 10.0, "range_mm": f.range_mm.round(), "rms_us": (f.rms_us * 100.0).round() / 100.0, "inliers": f.inliers, "observed": f.observed});
    json!({
        "accepted": out.accepted,
        "reject": out.reject,
        "snr_db": out.call.as_ref().map(|a| (a.snr_db * 10.0).round() / 10.0),
        "pipeline": out.direction().map(|d| json!({"az": (d.az_deg * 10.0).round() / 10.0, "el": (d.el_deg * 10.0).round() / 10.0, "range_mm": d.range_mm.round(), "cone95_deg": (d.cone95_deg * 100.0).round() / 100.0, "residual_rms_us": (d.residual_rms_us * 100.0).round() / 100.0, "ambiguous": d.ambiguous})),
        "gating_shift_us": out.arrivals().map(|a| (a.gating_shift_us * 10.0).round() / 10.0),
        "validation_fit_rms_us": out.arrivals().map(|a| (a.fit_rms_us * 100.0).round() / 100.0),
        "robust_fit": r.fit.as_ref().map(fit),
        "fit_source": r.fit_source,
        "envelope_fit": r.env_fit.as_ref().map(fit),
        "fit_vs_pipeline_deg": r.fit_vs_pipeline_deg.map(|x| (x * 10.0).round() / 10.0),
        "fit_vs_envelope_deg": r.fit_vs_env_deg.map(|x| (x * 10.0).round() / 10.0),
        "fit_vs_srp_deg": r.fit_vs_srp_deg.map(|x| (x * 10.0).round() / 10.0),
        "first_arrival_us": r.first_arrival_us.map(|x| x.round()),
        "channels": chans,
        "srp": r.srp.slices.iter().map(|s| json!({"slice_ms": [s.t0_ms, s.t1_ms], "level_db": (s.level_db * 10.0).round() / 10.0, "peak_az": s.peak_az_deg.round(), "peak_el": s.peak_el_deg.round(), "coherence": (s.peak_coherence * 100.0).round() / 100.0})).collect::<Vec<_>>(),
    })
}

fn fraction(opt: &HashMap<String, String>) -> f64 {
    opt.get("fraction").and_then(|f| f.parse::<f64>().ok()).unwrap_or(motion::DEFAULT_FRACTION)
}

fn returns_cfg(opt: &HashMap<String, String>) -> ReturnsConfig {
    ReturnsConfig { motion_fraction: fraction(opt), ..ReturnsConfig::default() }
}

/// The motion result in a few lines.
fn print_motion(m: Option<&MotionEstimate>, err: Option<&str>) {
    let Some(m) = m else {
        println!("   motion: none ({})", err.unwrap_or("?"));
        return;
    };
    let d = &m.delta;
    println!(
        "   motion (f = {:.0} %, {}): {:.3} +- {:.3} deg (noise only +- {:.3}) = {:.2} +- {:.2} deg/s over {:.1} ms (nominal {:.1}); az {:+.2} el {:+.2} deg/s; bearing {:.0} deg (+- {:.0}); significance {:.1} (p {:.3}); chi2/dof {:.1}",
        100.0 * m.fraction,
        if m.same_spectrum { "parts with the same spectrum" } else { "parts in different bands" },
        d.angle_deg,
        d.sigma_deg,
        d.sigma_noise_deg,
        d.rate_deg_s,
        d.rate_sigma_deg_s,
        m.dt_ms,
        m.dt_nominal_ms,
        d.rate_az_deg_s,
        d.rate_el_deg_s,
        d.bearing_deg,
        d.bearing_sigma_deg,
        d.significance,
        d.p_value,
        m.chi2_dof
    );
    for (name, s) in ["early", "late"].iter().zip(&m.segments) {
        println!(
            "     {name:<5} {:>5.1}-{:<5.1} ms (centre {:.1}), {:.1}-{:.1} kHz (rms {:.1}): az {:.3} el {:.3}, 1 sigma {:.3} x {:.3} deg, SNR {:.0} dB, {} channels, fit rms {:.2} us",
            s.t0_ms,
            s.t1_ms,
            s.centre_ms,
            s.band_hz.0 / 1000.0,
            s.band_hz.1 / 1000.0,
            s.rms_hz / 1000.0,
            s.az_deg,
            s.el_deg,
            s.ellipse.major_deg,
            s.ellipse.minor_deg,
            s.snr_db,
            s.channels,
            s.rms_us
        );
    }
    if let Some(n) = &m.note {
        println!("     note: {n}");
    }
}

fn print_human(id: &str, s: &Value) {
    println!("== {id}: {} (SNR {} dB)", if s["accepted"] == true { "accepted".to_string() } else { format!("rejected: {}", s["reject"].as_str().unwrap_or("?")) }, s["snr_db"]);
    if let Some(p) = s["pipeline"].as_object() {
        println!("   pipeline direction az {} el {} range {} mm, cone95 {} deg, residual {} us, gating shift {} us", p["az"], p["el"], p["range_mm"], p["cone95_deg"], p["residual_rms_us"], s["gating_shift_us"]);
    }
    println!("   robust fit ({}) {}; envelope fit {}; fit vs pipeline {} deg, vs envelope {} deg, vs SRP direct peak {} deg", s["fit_source"], s["robust_fit"], s["envelope_fit"], s["fit_vs_pipeline_deg"], s["fit_vs_envelope_deg"], s["fit_vs_srp_deg"]);
    let chans = s["channels"].as_array().cloned().unwrap_or_default();
    let which = |k: &str| chans.iter().filter(|c| c[k] == true).map(|c| c["ch"].as_str().unwrap_or("").to_string()).collect::<Vec<_>>();
    let (rp, dr) = (which("repicked"), which("dropped"));
    if !rp.is_empty() || !dr.is_empty() {
        println!("   geometric validation: re-picked {}; dropped {}", if rp.is_empty() { "-".into() } else { rp.join(", ") }, if dr.is_empty() { "-".into() } else { dr.join(", ") });
    }
    if let Some(t) = s["first_arrival_us"].as_f64() {
        println!("   the first strong arrival is {:.0} us before the picks: the pipeline locked onto a later arrival (reflection)", -t);
    }
    println!("   {:<8} {:>5} {:>9} {:>6} {:>12} {:>9} {:>8} {:>7} {:>8}  peaks (plain)", "port/st", "SNR", "pick-pred", "flag", "validation", "pipe res", "env-pred", "spread", "rel");
    for c in s["channels"].as_array().into_iter().flatten() {
        let f = |v: &Value| v.as_f64().map(|x| format!("{x:.1}")).unwrap_or("-".into());
        let val = match (c["repicked"] == true, c["dropped"] == true) {
            (true, _) => format!("re-pick {}", f(&c["raw_minus_pred_us"])),
            (_, true) => format!("drop {}", f(&c["raw_minus_pred_us"])),
            _ => String::new(),
        };
        println!(
            "   {:<8} {:>5} {:>9} {:>6} {:>12} {:>9} {:>8} {:>7} {:>8}  {}",
            c["ch"].as_str().unwrap_or(""),
            f(&c["snr_db"]),
            f(&c["pick_minus_pred_us"]),
            c["flag"].as_str().unwrap_or(""),
            val,
            f(&c["pipeline_res_us"]),
            f(&c["env_minus_pred_us"]),
            f(&c["band_spread_us"]),
            f(&c["band_spread_rel_us"]),
            c["top_peaks_plain"].as_array().map(|a| a.iter().filter_map(|x| x.as_str()).collect::<Vec<_>>().join(", ")).unwrap_or_default()
        );
    }
    for sl in s["srp"].as_array().into_iter().flatten() {
        println!("   SRP {:>11} ms: {:>6} dB re direct, peak az {:>4} el {:>4}, coherence {}", format!("{}..{}", sl["slice_ms"][0], sl["slice_ms"][1]), sl["level_db"], sl["peak_az"], sl["peak_el"], sl["coherence"]);
    }
}

/// The `probe_result` message the server would send for this call (see
/// server/src/returns.rs), so web tooling can use the CLI output directly.
fn message(id: u64, server_us: f64, call: &CallSpec, temp_c: f64, geometry: &str, out: &ProbeOutcome, compute_ms: f64, geom: &Geometry) -> Value {
    let an = out.call.as_ref();
    json!({
        "t": "probe_result", "id": id, "server_us": server_us, "call": call, "temp_c": temp_c, "geometry": geometry,
        "accepted": out.accepted, "reject": out.reject,
        "snr_db": an.map(|a| a.snr_db), "channel_snr_db": an.map(|a| a.channel_snr_db.clone()), "level_dbfs": an.map(|a| a.level_dbfs), "clipped": an.map(|a| a.clipped),
        "latency_ms": Value::Null, "direction": returns_model::direction_json(out),
        "arrivals": returns_model::arrivals_json(out),
        "compute_ms": compute_ms.round(),
        "returns": out.returns.as_ref().map(|r| payload(r, geom)),
        "motion": out.motion, "motion_error": out.motion_error, "motion_fraction": out.motion.as_ref().map(|m| m.fraction), "still": false, "motion_bias": Value::Null,
    })
}

fn write_out(opt: &HashMap<String, String>, v: &Value) {
    let s = serde_json::to_string(v).unwrap();
    match opt.get("out") {
        Some(p) => {
            std::fs::write(p, &s).unwrap_or_else(|e| die(&format!("{p}: {e}")));
            eprintln!("wrote {p} ({} bytes; probe_result message {} bytes)", s.len(), serde_json::to_string(&v["message"]).map(|x| x.len()).unwrap_or(0));
        }
        None => println!("{s}"),
    }
}

fn probe_file(a: &Args) {
    let p = PathBuf::from(a.opt.get("probe").unwrap());
    let meta: Value = serde_json::from_slice(&std::fs::read(&p).unwrap_or_else(|e| die(&format!("{}: {e}", p.display())))).unwrap_or_else(|e| die(&e.to_string()));
    let pcm = std::fs::read(p.with_extension("pcm")).unwrap_or_else(|e| die(&format!("pcm: {e}")));
    let frames = pcm.len() / (2 * CHANNELS);
    let chans: Vec<Vec<f64>> = (0..CHANNELS).map(|c| (0..frames).map(|f| i16::from_le_bytes([pcm[(f * CHANNELS + c) * 2], pcm[(f * CHANNELS + c) * 2 + 1]]) as f64).collect()).collect();
    let call: CallSpec = serde_json::from_value(meta["call"].clone()).unwrap_or_default();
    let geom = Geometry::nominal();
    let temp = a.opt.get("temp").and_then(|t| t.parse().ok()).unwrap_or(meta["temp_c"].as_f64().unwrap_or(21.0));
    let (model, label) = if a.opt.contains_key("geometry") {
        model_for(&a.opt, None, temp, &geom)
    } else {
        (serde_json::from_value(meta["model"].clone()).unwrap_or_else(|_| returns_model::nominal_model(&geom, temp)), meta["geometry"].as_str().unwrap_or("stored").to_string())
    };
    let t = std::time::Instant::now();
    let out = analyze_probe(&mut FftPlanner::new(), &chans, meta["first_frame"].as_f64().unwrap_or(0.0), meta["rate"].as_f64().unwrap_or(24_000.0), &call, &model, meta["gap"].as_bool().unwrap_or(false), &returns_cfg(&a.opt));
    let ms = t.elapsed().as_secs_f64() * 1e3;
    let s = summary(&out, &geom);
    print_human(&format!("probe {}", meta["id"]), &s);
    print_motion(out.motion.as_ref(), out.motion_error.as_deref());
    eprintln!("   geometry: {label}; computed in {ms:.0} ms");
    let msg = message(meta["id"].as_u64().unwrap_or(0), meta["server_us"].as_f64().unwrap_or(0.0), &call, temp, &label, &out, ms, &geom);
    let mut v = json!({"probe": meta, "geometry": label, "compute_ms": ms.round(), "summary": s, "message": msg});
    if a.opt.contains_key("full") {
        v["full"] = serde_json::to_value(&out).unwrap();
    }
    write_out(&a.opt, &v);
}

/// One call's motion line for `motion` mode, and the call's sample.
struct MotionRow {
    id: String,
    est: Result<MotionEstimate, String>,
}

/// Null statistics of `motion` mode (see the top of the file).
fn motion_report(rows: &[MotionRow], opt: &HashMap<String, String>) {
    let ok: Vec<&MotionEstimate> = rows.iter().filter_map(|r| r.est.as_ref().ok()).collect();
    println!("\n{} calls, {} with a motion estimate", rows.len(), ok.len());
    if ok.len() < 3 {
        return;
    }
    let stat = |v: &[f64]| -> (f64, f64, f64) {
        let n = v.len() as f64;
        let m = v.iter().sum::<f64>() / n;
        let sd = (v.iter().map(|x| (x - m).powi(2)).sum::<f64>() / (n - 1.0)).sqrt();
        let mut s = v.to_vec();
        s.sort_by(|a, b| a.partial_cmp(b).unwrap());
        (m, sd, s[s.len() / 2])
    };
    let med = |mut v: Vec<f64>| -> f64 {
        v.sort_by(|a, b| a.partial_cmp(b).unwrap());
        v[v.len() / 2]
    };
    let raw_az: Vec<f64> = ok.iter().map(|m| m.raw.d_deg[0]).collect();
    let raw_el: Vec<f64> = ok.iter().map(|m| m.raw.d_deg[1]).collect();
    let (maz, saz, _) = stat(&raw_az);
    let (mel, sel, _) = stat(&raw_el);
    let ang: Vec<f64> = ok.iter().map(|m| m.raw.angle_deg).collect();
    let sig: Vec<f64> = ok.iter().map(|m| (0.5 * (m.raw.cov_deg2[0][0] + m.raw.cov_deg2[1][1])).sqrt()).collect();
    let sig_n: Vec<f64> = ok.iter().map(|m| m.raw.sigma_noise_deg).collect();
    let z: Vec<f64> = ok.iter().map(|m| m.raw.significance).collect();
    let p5 = ok.iter().filter(|m| m.raw.p_value < 0.05).count() as f64 / ok.len() as f64;
    let dt = med(ok.iter().map(|m| m.dt_ms).collect());
    println!("fraction {:.3}, dt {:.1} ms; segments {} / {} kHz (rms), SNR {:.0} / {:.0} dB (medians)", ok[0].fraction, dt, med(ok.iter().map(|m| m.segments[0].rms_hz / 1000.0).collect()), med(ok.iter().map(|m| m.segments[1].rms_hz / 1000.0).collect()), med(ok.iter().map(|m| m.segments[0].snr_db).collect()), med(ok.iter().map(|m| m.segments[1].snr_db).collect()));
    println!("raw early -> late difference: mean [{maz:+.3}, {mel:+.3}] deg (|mean| {:.3}, se {:.3}/{:.3}), scatter [{saz:.3}, {sel:.3}] deg; median |d| {:.3} deg", maz.hypot(mel), saz / (ok.len() as f64).sqrt(), sel / (ok.len() as f64).sqrt(), med(ang.clone()));
    println!("  stated 1 sigma per axis: median {:.3} deg (noise only {:.3}); median chi2/dof {:.1}; median significance {:.2}; p < 5 %: {:.0} %", med(sig.clone()), med(sig_n.clone()), med(ok.iter().map(|m| m.chi2_dof).collect()), med(z), 100.0 * p5);
    println!("  as a rate: scatter {:.2} / {:.2} deg/s per axis; 2 sigma (pooled scatter) = minimum detectable rate {:.1} deg/s", saz / (dt * 1e-3), sel / (dt * 1e-3), 2.0 * ((saz * saz + sel * sel) / 2.0).sqrt() / (dt * 1e-3));
    // Leave-one-out stationary bias, as the server applies it.
    let samples: Vec<BiasSample> = ok.iter().map(|m| m.sample.clone()).collect();
    let mut corr: Vec<[f64; 2]> = Vec::new();
    let mut near = 0;
    for (i, m) in ok.iter().enumerate() {
        let others: Vec<BiasSample> = samples.iter().enumerate().filter(|(j, _)| *j != i).map(|(_, s)| s.clone()).collect();
        let mut e = (*m).clone();
        let b = motion::bias_from(&others, m.az_deg, m.el_deg);
        near += b.as_ref().is_some_and(|b| b.near) as usize;
        motion::apply_bias(&mut e, b);
        corr.push(e.delta.d_deg);
    }
    let (caz, csz, _) = stat(&corr.iter().map(|c| c[0]).collect::<Vec<_>>());
    let (cel, cse, _) = stat(&corr.iter().map(|c| c[1]).collect::<Vec<_>>());
    println!("after a leave-one-out stationary bias ({near} of {} from calls within {} deg): mean [{caz:+.3}, {cel:+.3}], scatter [{csz:.3}, {cse:.3}] deg; minimum detectable rate {:.1} deg/s", ok.len(), motion::BIAS_NEAR_DEG, 2.0 * ((csz * csz + cse * cse) / 2.0).sqrt() / (dt * 1e-3));
    if let Some(p) = opt.get("out") {
        let v = json!({"rows": rows.iter().map(|r| json!({"id": r.id, "motion": r.est.as_ref().ok(), "error": r.est.as_ref().err()})).collect::<Vec<_>>()});
        std::fs::write(p, serde_json::to_string(&v).unwrap()).unwrap_or_else(|e| die(&format!("{p}: {e}")));
        eprintln!("wrote {p}");
    }
}

fn motion_line(id: &str, est: &Result<MotionEstimate, String>) {
    match est {
        Ok(m) => println!(
            "{id:<22} az {:6.1} el {:5.1} | d [{:+.3} {:+.3}] = {:.3} +- {:.3} deg (noise {:.3}) | {:5.1} +- {:4.1} deg/s | sig {:4.1} | chi2 {:5.1} | SNR {:3.0}/{:3.0} | {} ch",
            m.az_deg, m.el_deg, m.raw.d_deg[0], m.raw.d_deg[1], m.raw.angle_deg, m.raw.sigma_deg, m.raw.sigma_noise_deg, m.raw.rate_deg_s, m.raw.rate_sigma_deg_s, m.raw.significance, m.chi2_dof, m.segments[0].snr_db, m.segments[1].snr_db, m.segments[0].channels
        ),
        Err(e) => println!("{id:<22} -- {e}"),
    }
}

/// `--probes DIR motion`: every saved probe.
fn probes_motion(a: &Args) {
    let dir = PathBuf::from(a.opt.get("probes").unwrap());
    let mut files: Vec<PathBuf> = std::fs::read_dir(&dir).unwrap_or_else(|e| die(&format!("{}: {e}", dir.display()))).flatten().map(|e| e.path()).filter(|p| p.extension().is_some_and(|x| x == "json")).collect();
    files.sort();
    let geom = Geometry::nominal();
    let f = fraction(&a.opt);
    let mut planner = FftPlanner::new();
    let mut rows = Vec::new();
    for p in files {
        let Ok(sp) = returns_model::load_probe(&p) else { continue };
        let temp = a.opt.get("temp").and_then(|t| t.parse().ok()).unwrap_or(sp.temp_c);
        let model = if a.opt.contains_key("geometry") { model_for(&a.opt, None, temp, &geom).0 } else { sp.model.clone().unwrap_or_else(|| returns_model::nominal_model(&geom, temp)) };
        let id = format!("{} {}", p.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default(), sp.call.label());
        let est = match session::process_call(&mut planner, &sp.chans, sp.first_frame, sp.rate, &sp.call, &model, None, sp.gap) {
            Some(o) => motion_of(&mut planner, &sp.chans, sp.first_frame, sp.rate, &sp.call, &model, &o, f),
            None => Err("window too short".into()),
        };
        motion_line(&id, &est);
        rows.push(MotionRow { id, est });
    }
    motion_report(&rows, &a.opt);
}

fn main() {
    let a = args();
    if a.opt.contains_key("probes") {
        return probes_motion(&a);
    }
    if a.opt.contains_key("probe") {
        return probe_file(&a);
    }
    if a.pos.len() < 2 {
        eprintln!("usage: see the top of server/src/bin/pacal-returns.rs");
        std::process::exit(2);
    }
    let dir = PathBuf::from(&a.pos[0]);
    let meta: Value = serde_json::from_slice(&std::fs::read(dir.join("meta.json")).unwrap_or_else(|e| die(&format!("meta.json: {e}")))).unwrap_or_else(|e| die(&e.to_string()));
    let temp = a.opt.get("temp").and_then(|t| t.parse().ok()).unwrap_or(meta["temp_c"].as_f64().unwrap_or(21.0));
    let session_call: CallSpec = serde_json::from_value(meta["call"].clone()).unwrap_or_default();
    let geom = Geometry::nominal();
    let (model, label) = model_for(&a.opt, Some(&dir), temp, &geom);
    eprintln!("session {} at {temp} C; geometry: {label}", meta["id"].as_str().unwrap_or("?"));
    let emits = read_jsonl(&dir.join("events.jsonl"));
    let dets = read_jsonl(&dir.join("detections.jsonl"));
    let t = std::time::Instant::now();
    let epochs = read_audio(&dir.join("audio.pac"));
    eprintln!("audio: {} epoch(s), {:.1} s, read in {:.1} s", epochs.len(), epochs.values().map(|e| (e.end() - e.base) as f64 / e.rate as f64).sum::<f64>(), t.elapsed().as_secs_f64());

    // Calls to process: (detection index or None, emit).
    let targets: Vec<(Option<&Value>, &Value)> = if a.pos[1] == "list" || a.pos[1] == "motion" {
        emits.iter().map(|e| (dets.iter().find(|d| d["emit_id"] == e["id"]), e)).collect()
    } else if let Some(n) = a.pos[1].strip_prefix('#') {
        let n: usize = n.parse().unwrap_or_else(|_| die("bad #N"));
        let d = dets.iter().find(|d| d["id"].as_u64() == Some(n as u64)).unwrap_or_else(|| die("no such detection"));
        let e = emits.iter().find(|e| e["id"] == d["emit_id"]).unwrap_or_else(|| die("detection without emit"));
        vec![(Some(d), e)]
    } else {
        let id: u64 = a.pos[1].parse().unwrap_or_else(|_| die("call must be an emit id or #N"));
        let e = emits.iter().find(|e| e["id"].as_u64() == Some(id)).unwrap_or_else(|| die("no such emit"));
        vec![(dets.iter().find(|d| d["emit_id"] == e["id"]), e)]
    };
    let list = a.pos[1] == "list";
    let motion_mode = a.pos[1] == "motion";
    let mut motion_rows: Vec<MotionRow> = Vec::new();
    if list {
        println!("det   emit        stored            resid  SNR | now               | robust fit rms  flags (warn/bad: ports)                 | validation (re-picked/dropped) | vs pipe  vs env  vs SRP | SRP dB re direct per slice");
    }
    let mut planner = FftPlanner::new();
    for (det, emit) in targets {
        let server_us = emit["server_us"].as_f64().unwrap_or(0.0);
        let call: CallSpec = serde_json::from_value(emit["call"].clone()).unwrap_or_else(|_| session_call.clone());
        // The stream the server used (from the detection), else any epoch whose clock covers it.
        let key = det.and_then(|d| Some((d["stream"][0].as_u64()? as u32, d["stream"][1].as_u64()? as u32)));
        let mut cut = None;
        for (k, ep) in &epochs {
            if key.is_some_and(|x| x != *k) || !ep.tb.ready() {
                continue;
            }
            let f0 = ep.tb.us_to_frame(server_us - WINDOW_BEFORE_S * 1e6).max(0.0) as u64;
            let f1 = ep.tb.us_to_frame(server_us + (WINDOW_AFTER_S + call.duration()) * 1e6).max(0.0) as u64;
            if let Some((chans, gap)) = ep.window(f0.max(ep.base), f1) {
                cut = Some((chans, gap, f0.max(ep.base), ep.rate as f64));
                break;
            }
        }
        if cut.is_none() {
            // No device clock: centre on the server's detection.
            if let (Some(d), Some(k)) = (det, key) {
                if let (Some(ep), Some(sf)) = (epochs.get(&k), d["start_frame"].as_f64()) {
                    let f0 = (sf - 0.1 * ep.rate as f64).max(ep.base as f64) as u64;
                    let f1 = (sf + (0.3 + call.duration()) * ep.rate as f64) as u64;
                    if let Some((chans, gap)) = ep.window(f0, f1) {
                        cut = Some((chans, gap, f0, ep.rate as f64));
                    }
                }
            }
        }
        let id = format!("emit {}{}", emit["id"], det.map(|d| format!(" (#{})", d["id"])).unwrap_or_default());
        let Some((chans, gap, f0, rate)) = cut else {
            eprintln!("{id}: no audio covers it");
            continue;
        };
        if motion_mode {
            if a.opt.contains_key("ok-only") && !det.is_some_and(|d| d["ok"] == true) {
                continue;
            }
            let est = match session::process_call(&mut planner, &chans, f0 as f64, rate, &call, &model, None, gap) {
                Some(o) => motion_of(&mut planner, &chans, f0 as f64, rate, &call, &model, &o, fraction(&a.opt)),
                None => Err("window too short".into()),
            };
            motion_line(&id, &est);
            motion_rows.push(MotionRow { id, est });
            continue;
        }
        let t = std::time::Instant::now();
        let out = analyze_probe(&mut planner, &chans, f0 as f64, rate, &call, &model, gap, &returns_cfg(&a.opt));
        let ms = t.elapsed().as_secs_f64() * 1e3;
        let s = summary(&out, &geom);
        let start_diff = match (det.and_then(|d| d["start_frame"].as_f64()), out.call.as_ref()) {
            (Some(a), Some(b)) => Some(b.start_frame - a),
            _ => None,
        };
        if list {
            let r = out.returns.as_ref();
            let flags = |want: Flag| -> Vec<String> { r.map(|r| r.channels.iter().filter(|c| c.flag == want).map(|c| geom.mics[c.channel].port.clone()).collect()).unwrap_or_default() };
            let ports = |f: &dyn Fn(&pacal_core::returns::ChannelReturns) -> bool| -> String { r.map(|r| r.channels.iter().filter(|c| f(c)).map(|c| geom.mics[c.channel].port.clone()).collect::<Vec<_>>().join(",")).unwrap_or_default() };
            let now: String = if out.accepted { "ok".to_string() } else { out.reject.as_deref().unwrap_or("").chars().take(16).collect() };
            let stored = det.map(|d| if d["ok"] == true { "ok".to_string() } else { d["reject"].as_str().unwrap_or("").chars().take(16).collect() }).unwrap_or("-".into());
            println!(
                "{:>4} {:>10} {:<17} {:>6} {:>4} | {:<17} | {:>6}  w{} b{} {:<34} | {:<30} | {:>6} {:>6} {:>6} | {}",
                det.map(|d| d["id"].to_string()).unwrap_or("-".into()),
                emit["id"],
                stored,
                det.and_then(|d| d["direction"]["residual_rms_us"].as_f64()).map(|x| format!("{x:.1}")).unwrap_or("-".into()),
                s["snr_db"].as_f64().map(|x| format!("{x:.0}")).unwrap_or("-".into()),
                now,
                s["robust_fit"]["rms_us"].as_f64().map(|x| format!("{x:.1}")).unwrap_or("-".into()),
                flags(Flag::Warn).len(),
                flags(Flag::Bad).len(),
                format!("{}/{}", flags(Flag::Warn).join(","), flags(Flag::Bad).join(",")),
                format!("{}/{}", ports(&|c| c.repicked), ports(&|c| c.dropped)),
                s["fit_vs_pipeline_deg"].as_f64().map(|x| format!("{x:.1}")).unwrap_or("-".into()),
                s["fit_vs_envelope_deg"].as_f64().map(|x| format!("{x:.1}")).unwrap_or("-".into()),
                s["fit_vs_srp_deg"].as_f64().map(|x| format!("{x:.1}")).unwrap_or("-".into()),
                s["srp"].as_array().map(|v| v.iter().skip(1).map(|x| format!("{:.0}", x["level_db"].as_f64().unwrap_or(f64::NAN))).collect::<Vec<_>>().join(" ")).unwrap_or_default()
            );
            continue;
        }
        print_human(&id, &s);
        print_motion(out.motion.as_ref(), out.motion_error.as_deref());
        eprintln!("   computed in {ms:.0} ms; start frame vs the session's detection: {:?} samples", start_diff.map(|d| (d * 100.0).round() / 100.0));
        let stored = det.map(|d| {
            let mut d = d.clone();
            if let Some(o) = d["direction"].as_object_mut() {
                o.remove("map");
            }
            d
        });
        let mut v = json!({
            "session": meta["id"], "emit": emit, "geometry": label, "temp_c": temp, "compute_ms": ms.round(),
            "start_frame_vs_stored": start_diff,
            "stored": stored,
            "summary": s,
            "message": message(emit["id"].as_u64().unwrap_or(0), server_us, &call, temp, &label, &out, ms, &geom),
        });
        if a.opt.contains_key("full") {
            v["full"] = serde_json::to_value(&out).unwrap();
        }
        write_out(&a.opt, &v);
    }
    if motion_mode {
        motion_report(&motion_rows, &a.opt);
    }
}
