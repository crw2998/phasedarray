//! pacal-sim: phased-array calibration simulator.
//!
//!   pacal-sim eval    [--calls N] [--dist D] [--trials T] [--seed S] [--table-z MM|none] [--table-coef K] [--table-lowpass HZ]
//!                     [--reverb] [--shadow P [--shadow-max N] [--shadow-direct G] [--shadow-echo G] [--shadow-delay LO,HI]]
//!                     [--guard MM] [--noise LSB] [--level LSB] [--jitter US] [--no-solve] [--below FRAC] [--delay-prior US] [--dump-features CSV] [--json]
//!                     [--call NAME]   (a call of the app: chirp (default), wide, low, noise, motion90, bird, sibilant, thrush, ...)
//!   pacal-sim sweep   [--trials T] [--table-z MM|none] [--jitter US]  (study table: calls x direction spread)
//!   pacal-sim stream  --url URL --token-file F [--calls N] [--interval S] [--fast] [--seed S] [--dist D] [--table-z MM|none] [--surface MM] [--truth-out F]
//!                     [UPLINK]   (UPLINK: see below)
//!   pacal-sim follow  --url URL --token-file F [--minutes M] [--seed S]   (renders calls for a real phone page)
//!   pacal-sim compare --truth F --result F
//!   pacal-sim probe-device --url URL --token-file F --schedule F [--calls N] [--every S] [--lag S] [--seed S]
//!       (Returns mode check: streams like the device, renders a call every S s with a ceiling and a
//!        wall reflector, and appends each call's emission time and source to F before it plays,
//!        for tools/returns_e2e.mjs to send as a phone probe) [UPLINK]
//!
//!   pacal-sim motion  [--calls chirp,motion,noise] [--durs 60,90,150] [--rates 0,5,30,100] [--ranges 1000]
//!                     [--noise 4] [--level 150] [--fractions 0.3333] [--room free|board|disp|reverb] [--trials 40]
//!                     [--pos-sigma MM] [--delay-sigma US] [--seed S] [--json] [--verbose]   (Monte Carlo of the Returns "Motion" analysis on moving sources;
//!                     calls: chirp | motion (3 sweeps) | noise, at each duration, or a preset name: bird, sibilant, thrush, ...)
//!
//! D: full | ring | high | low | oneside.
//!
//! UPLINK (stream, probe-device): `--packet-ms N` packet length (default 100;
//! firmware 0.3.0 sends 20), and either `--ws` (WebSocket `/api/ingest/ws`
//! like firmware 0.3.0: one packet per binary message, freed on `ack`, resent
//! after a reconnect, telemetry text every 2 s, a ping every 10 s) or HTTPS
//! POST batches of whatever is queued, up to `--batch N` packets (default
//! 16), each followed by `--post-rtt-ms MS` of simulated round trip (0.2.x
//! firmware over Wi-Fi: ~200). Both run on their own thread.

use pacal_core::geometry::Gauge;
use pacal_core::signals::CallSpec;
use pacal_sim::device::DeviceEmu;
use pacal_sim::eval::{run_trial, Dist, EvalConfig, EvalResult};
use pacal_sim::synth::{mix, render_call, Rendered, Rng, Room, Scene, Shadow, Truth, FS48};
use rustfft::FftPlanner;
use std::collections::HashMap;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

fn args() -> (String, HashMap<String, String>) {
    let mut it = std::env::args().skip(1);
    let cmd = it.next().unwrap_or_else(|| "help".into());
    let mut m = HashMap::new();
    let v: Vec<String> = it.collect();
    let mut i = 0;
    while i < v.len() {
        if let Some(k) = v[i].strip_prefix("--") {
            if i + 1 < v.len() && !v[i + 1].starts_with("--") {
                m.insert(k.to_string(), v[i + 1].clone());
                i += 2;
            } else {
                m.insert(k.to_string(), "1".into());
                i += 1;
            }
        } else {
            i += 1;
        }
    }
    (cmd, m)
}

fn dist_of(s: Option<&String>) -> Dist {
    match s.map(String::as_str) {
        Some("ring") => Dist::Ring,
        Some("high") => Dist::HighOnly,
        Some("low") => Dist::LowOnly,
        Some("oneside") => Dist::OneSide,
        _ => Dist::Full,
    }
}

fn num<T: std::str::FromStr>(m: &HashMap<String, String>, k: &str, d: T) -> T {
    m.get(k).and_then(|v| v.parse().ok()).unwrap_or(d)
}

fn eval_cfg(m: &HashMap<String, String>) -> EvalConfig {
    let mut c = EvalConfig { calls: num(m, "calls", 60), dist: dist_of(m.get("dist")), seed: num(m, "seed", 1), ..Default::default() };
    match m.get("table-z").map(String::as_str) {
        Some("none") => c.room.table_z_mm = None,
        Some(z) => c.room.table_z_mm = z.parse().ok(),
        None => {}
    }
    if m.contains_key("reverb") {
        c.room = Room::reverberant(c.room.table_z_mm, c.room.table_coef);
    }
    if m.get("no-wall").is_some() {
        c.room.wall_x_mm = None;
    }
    c.room.table_coef = num(m, "table-coef", c.room.table_coef);
    c.room.table_lowpass_hz = m.get("table-lowpass").and_then(|v| v.parse().ok());
    if let Some(p) = m.get("shadow").and_then(|v| v.parse::<f64>().ok()) {
        let delay = m.get("shadow-delay").and_then(|v| v.split_once(',')).and_then(|(a, b)| Some((a.parse().ok()?, b.parse().ok()?))).unwrap_or((60.0, 400.0));
        c.shadow = Some(Shadow { prob: p, max_channels: num(m, "shadow-max", 3), direct_gain: num(m, "shadow-direct", 0.3), echo_gain: num(m, "shadow-echo", 1.0), delay_us: delay });
    }
    c.no_solve = m.contains_key("no-solve");
    c.below_frac = num(m, "below", 0.0);
    c.dump_features = m.get("dump-features").cloned();
    c.delay_prior_us = m.get("delay-prior").and_then(|v| v.parse().ok());
    c.guard_height_mm = m.get("guard").and_then(|v| v.parse().ok());
    c.noise_lsb = num(m, "noise", c.noise_lsb);
    c.level_lsb_at_1m = num(m, "level", c.level_lsb_at_1m);
    c.pos_sigma_mm = num(m, "pos-sigma", c.pos_sigma_mm);
    c.delay_sigma_us = num(m, "delay-sigma", c.delay_sigma_us);
    c.jitter_us = num(m, "jitter", c.jitter_us);
    if let Some(name) = m.get("call") {
        c.call = CallSpec::preset(name).unwrap_or_else(|| {
            eprintln!("unknown call {name} (chirp, wide, low, noise, chirp150, noise150, motion60/90/150, bird, sibilant, thrush)");
            std::process::exit(2)
        });
    }
    c
}

fn line(r: &EvalResult) -> String {
    format!(
        "{}\n  picks: {} rejected, {}/{} valid arrivals off > 20 us (median |err| {:.2} us); shadowed channels right/dropped/wrong {}/{}/{}, shadowed calls rejected {} | live cone95 covers {:.0}% (median {:.1} deg), {} calls > 10 deg off | {:.0} ms/call | gating shift {:.2} us, layer shift {:.2} us | surface echo {:.2} at {:.0} mm ({} calls)",
        line_cal(r),
        r.rejected,
        r.wrong_picks,
        r.arrivals_checked,
        r.arrival_err_median_us,
        r.shadowed_right,
        r.shadowed_dropped,
        r.shadowed_wrong,
        r.shadowed_calls_rejected,
        100.0 * r.cone95_coverage_live,
        r.cone95_median_live_deg,
        r.live_dir_err_over_10deg,
        r.ms_per_call,
        r.median_gating_shift_us,
        r.median_layer_shift_us,
        r.surface_echo_median,
        r.surface_echo_h_mm,
        r.surface_echo_calls
    )
}

fn line_cal(r: &EvalResult) -> String {
    format!(
        "{}\n  xy err {:.3} mm, z err {:.3} mm, max sigma z {:.3} mm, mean |corr(z, delay)| {:.2}, calls from below {}",
        line_cal0(r),
        r.xy_rms_err_mm,
        r.z_rms_err_mm,
        r.max_sigma_z_mm,
        r.mean_abs_corr_z_delay,
        r.below_used
    )
}

fn line_cal0(r: &EvalResult) -> String {
    format!(
        "calls {:3} used {:3} | pos err {:.3} mm (max {:.3}; uncal {:.3}) | delay err {:.2} us (max {:.2}; uncal {:.2}) | reported max sigma {:.3} mm {:.2} us | within 95%: {:.0}% | dir err {:.2} -> {:.2} deg | cone95 cover {:.0}% | {}{}",
        r.calls,
        r.used,
        r.pos_rms_err_mm,
        r.pos_max_err_mm,
        r.uncalibrated_pos_rms_mm,
        r.delay_rms_err_us,
        r.delay_max_err_us,
        r.uncalibrated_delay_rms_us,
        r.reported_max_sigma_pos_mm,
        r.reported_max_sigma_delay_us,
        100.0 * r.within_95,
        r.dir_err_median_nominal_deg,
        r.dir_err_median_calibrated_deg,
        100.0 * r.cone95_coverage_calibrated,
        r.verdict,
        r.error.as_ref().map(|e| format!(" ERROR {e}")).unwrap_or_default()
    )
}

fn main() {
    let (cmd, m) = args();
    match cmd.as_str() {
        "eval" => {
            let trials: u64 = num(&m, "trials", 1);
            let base = eval_cfg(&m);
            let mut all = Vec::new();
            for t in 0..trials {
                let cfg = EvalConfig { seed: base.seed + t, ..base.clone() };
                let r = run_trial(&cfg);
                if m.contains_key("json") {
                    println!("{}", serde_json::to_string(&r).unwrap());
                } else {
                    println!("{}", line(&r));
                }
                all.push(r);
            }
        }
        "sweep" => sweep(&m),
        "stream" => stream(&m),
        "follow" => follow(&m),
        "compare" => compare(&m),
        "probe-device" => probe_device(&m),
        "motion" => motion_study(&m),
        _ => {
            eprintln!("usage: see the top of sim/src/main.rs (eval | sweep | stream | follow | compare | probe-device)");
            std::process::exit(2);
        }
    }
}

fn list<T: std::str::FromStr>(m: &HashMap<String, String>, k: &str, d: &str) -> Vec<T> {
    m.get(k).map(String::as_str).unwrap_or(d).split(',').filter_map(|x| x.trim().parse().ok()).collect()
}

/// Monte Carlo of the motion analysis (see sim/src/motion.rs): one table row
/// per call x duration x fraction x range x noise x rate.
fn motion_study(m: &HashMap<String, String>) {
    use pacal_sim::motion::{call_named, room_named, run_motion_trial, summarize, MotionTrialConfig};
    let calls: Vec<String> = list(m, "calls", "chirp,motion,noise");
    let durs: Vec<f64> = list(m, "durs", "60,90,150");
    let rates: Vec<f64> = list(m, "rates", "0,5,30,100");
    let ranges: Vec<f64> = list(m, "ranges", "1000");
    let noises: Vec<f64> = list(m, "noise", "4");
    let fractions: Vec<f64> = list(m, "fractions", "0.333333");
    let trials: u64 = num(m, "trials", 40);
    let seed: u64 = num(m, "seed", 1);
    let level: f64 = num(m, "level", 150.0);
    let room_name = m.get("room").cloned().unwrap_or_else(|| "free".into());
    let (room, disp) = room_named(&room_name).unwrap_or_else(|| {
        eprintln!("unknown room {room_name}");
        std::process::exit(2)
    });
    let json = m.contains_key("json");
    if !json {
        println!("room: {room_name}; {trials} trials per row; error = estimate - truth (displacement between the segments' timing centres)");
        println!("| call | f | range m | noise LSB | rate deg/s | est. | dt ms | SNR early/late dB | bias along deg (se) | sd along / across deg | stated sigma (noise only) deg | z sd (noise only) | in 95% ellipse | rate est / true | p<5% | MDR 2 sigma deg/s (stated) | chi2/dof | ms |");
        println!("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|");
    }
    let mut planner = FftPlanner::new();
    for name in &calls {
        let durs_here: Vec<f64> = if matches!(name.as_str(), "chirp" | "motion" | "sweeps" | "noise") { durs.clone() } else { vec![0.0] };
        for &dur in &durs_here {
            let Some(call) = call_named(name, dur) else {
                eprintln!("unknown call {name}");
                continue;
            };
            for &f in &fractions {
                for &range in &ranges {
                    for &noise in &noises {
                        for &rate in &rates {
                            let rs: Vec<_> = (0..trials)
                                .map(|t| {
                                    let cfg = MotionTrialConfig {
                                        call: call.clone(),
                                        fraction: f,
                                        rate_deg_s: rate,
                                        range_mm: range,
                                        noise_lsb: noise,
                                        level_lsb_at_1m: level,
                                        room: room.clone(),
                                        dispersion_us_per_khz: disp.clone(),
                                        seed: seed * 1_000_003 + t * 7919 + (rate as u64) * 31,
                                        pos_sigma_mm: num(m, "pos-sigma", 0.5),
                                        delay_sigma_us: num(m, "delay-sigma", 1.0),
                                        ..MotionTrialConfig::default()
                                    };
                                    run_motion_trial(&cfg, &mut planner)
                                })
                                .collect();
                            if m.contains_key("verbose") {
                                for t in &rs {
                                    if let Some(e) = &t.est {
                                        let d = e.raw.d_deg;
                                        eprintln!(
                                            "  range {:.0} az {:5.1} el {:4.1} travel {:5.1}: truth [{:+.3} {:+.3}] est [{:+.3} {:+.3}] err [{:+.3} {:+.3}] sigma {:.3} chi2 {:.1} early {:.1}/{:.1} late {:.1}/{:.1} resid e {:?} l {:?}",
                                            e.range_mm, t.az_deg, t.el_deg, t.travel_deg, t.truth_d_deg[0], t.truth_d_deg[1], d[0], d[1], d[0] - t.truth_d_deg[0], d[1] - t.truth_d_deg[1], e.raw.sigma_deg, e.chi2_dof,
                                            e.segments[0].az_deg, e.segments[0].el_deg, e.segments[1].az_deg, e.segments[1].el_deg,
                                            e.segments[0].resid_us.map(|r| r.map(|v| (v * 10.0).round() / 10.0)), e.segments[1].resid_us.map(|r| r.map(|v| (v * 10.0).round() / 10.0))
                                        );
                                    } else {
                                        eprintln!("  az {:5.1} el {:4.1}: {:?}", t.az_deg, t.el_deg, t.error);
                                    }
                                }
                            }
                            let s = summarize(&rs);
                            if json {
                                println!("{}", serde_json::json!({"call": call.label(), "fraction": f, "range_mm": range, "noise_lsb": noise, "rate_deg_s": rate, "room": room_name, "stats": s}));
                                continue;
                            }
                            println!(
                                "| {} | {:.2} | {:.1} | {} | {} | {}/{} | {:.1} | {:.0}/{:.0} | {:+.3} ({:.3}) | {:.3} / {:.3} | {:.3} ({:.3}) | {:.2} ({:.2}) | {:.0}% | {} | {:.0}% | {:.1} ({:.1}) | {:.1} | {:.0} |",
                                call.label(),
                                f,
                                range / 1000.0,
                                noise,
                                rate,
                                s.estimated,
                                s.trials,
                                s.dt_ms,
                                s.snr_early_db,
                                s.snr_late_db,
                                s.along_mean_deg,
                                s.along_se_deg,
                                s.along_sd_deg,
                                s.perp_sd_deg,
                                s.sigma_deg,
                                s.sigma_noise_deg,
                                s.z_sd,
                                s.z_sd_noise,
                                100.0 * s.cover95,
                                if s.rate_ratio.is_finite() { format!("{:.3}", s.rate_ratio) } else { "-".into() },
                                100.0 * s.detected,
                                s.mdr_2sigma_deg_s,
                                s.mdr_stated_deg_s,
                                s.chi2_dof,
                                s.ms_median
                            );
                            if !s.errors.is_empty() {
                                eprintln!("  ({} {f:.2} {rate}: {:?})", call.label(), s.errors);
                            }
                        }
                    }
                }
            }
        }
    }
}

fn agg(v: &[EvalResult], f: impl Fn(&EvalResult) -> f64) -> (f64, f64) {
    let xs: Vec<f64> = v.iter().filter(|r| r.solved).map(f).collect();
    if xs.is_empty() {
        return (f64::NAN, f64::NAN);
    }
    let mean = xs.iter().sum::<f64>() / xs.len() as f64;
    let max = xs.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    (mean, max)
}

fn sweep(m: &HashMap<String, String>) {
    let trials: u64 = num(m, "trials", 4);
    let base = eval_cfg(m);
    println!("| directions | calls | solved | pos err RMS mm (worst trial) | delay err RMS us (worst) | reported max sigma mm / us | errors within 1.96 sigma | dir err deg uncal -> cal | 'good' verdicts |");
    println!("|---|---|---|---|---|---|---|---|---|");
    for (dname, d) in [("full hemisphere", Dist::Full), ("ring 25-40 deg", Dist::Ring), ("overhead only (50-85 deg)", Dist::HighOnly), ("one side (+-60 deg)", Dist::OneSide)] {
        for calls in [10usize, 15, 20, 30, 45, 60, 90] {
            let rs: Vec<EvalResult> = (0..trials).map(|t| run_trial(&EvalConfig { calls, dist: d, seed: 1000 + t * 7 + calls as u64, ..base.clone() })).collect();
            let solved = rs.iter().filter(|r| r.solved).count();
            let (pe, pw) = agg(&rs, |r| r.pos_rms_err_mm);
            let (de, dw) = agg(&rs, |r| r.delay_rms_err_us);
            let (sp, _) = agg(&rs, |r| r.reported_max_sigma_pos_mm);
            let (sd, _) = agg(&rs, |r| r.reported_max_sigma_delay_us);
            let (w95, _) = agg(&rs, |r| r.within_95);
            let (dn, _) = agg(&rs, |r| r.dir_err_median_nominal_deg);
            let (dc, _) = agg(&rs, |r| r.dir_err_median_calibrated_deg);
            let good = rs.iter().filter(|r| r.verdict == "good").count();
            println!(
                "| {dname} | {calls} | {solved}/{trials} | {pe:.3} ({pw:.3}) | {de:.2} ({dw:.2}) | {sp:.3} / {sd:.2} | {:.0}% | {dn:.2} -> {dc:.2} | {good}/{trials} |",
                100.0 * w95
            );
        }
    }
}

// ---------------------------------------------------------------- live modes

fn now_us() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_micros() as f64
}

struct Client {
    agent: ureq::Agent,
    base: String,
    auth: String,
}

impl Client {
    fn new(m: &HashMap<String, String>) -> Self {
        let base = m.get("url").cloned().unwrap_or_else(|| "http://127.0.0.1:8000".into()).trim_end_matches('/').to_string();
        let tf = m.get("token-file").expect("--token-file required");
        let token = std::fs::read_to_string(tf).expect("read token file").trim().to_string();
        let agent: ureq::Agent = ureq::Agent::config_builder().timeout_global(Some(Duration::from_secs(30))).http_status_as_error(false).build().into();
        Self { agent, base, auth: format!("Bearer {token}") }
    }
    fn upload(&self, body: &[u8]) -> Result<serde_json::Value, String> {
        let mut r = self
            .agent
            .post(&format!("{}/api/ingest", self.base))
            .header("Authorization", &self.auth)
            .header("Content-Type", "application/octet-stream")
            .send(body)
            .map_err(|e| e.to_string())?;
        let st = r.status().as_u16();
        let v: serde_json::Value = r.body_mut().read_json().map_err(|e| format!("{st}: {e}"))?;
        if st != 200 {
            return Err(format!("{st}: {v}"));
        }
        Ok(v)
    }
    fn event(&self, ev: serde_json::Value) -> Result<serde_json::Value, String> {
        let mut r = self.agent.post(&format!("{}/api/ingest/events", self.base)).header("Authorization", &self.auth).send_json(&ev).map_err(|e| e.to_string())?;
        let st = r.status().as_u16();
        let v: serde_json::Value = r.body_mut().read_json().map_err(|e| format!("{st}: {e}"))?;
        if st != 200 {
            return Err(format!("{st}: {v}"));
        }
        Ok(v)
    }
    fn emits(&self, since: u64) -> Result<serde_json::Value, String> {
        let mut r = self.agent.get(&format!("{}/api/ingest/events?since={since}", self.base)).header("Authorization", &self.auth).call().map_err(|e| e.to_string())?;
        r.body_mut().read_json().map_err(|e| e.to_string())
    }
}

// ---------------------------------------------------------------- uplink

/// Packet length from `--packet-ms` (output frames at 24 kHz).
fn packet_frames(m: &HashMap<String, String>) -> usize {
    (num::<f64>(m, "packet-ms", 100.0) * 24.0).round().max(24.0) as usize
}

/// The device uplink thread: packets go in, it sends them (WebSocket or POST).
struct Uplink {
    tx: Option<std::sync::mpsc::Sender<Vec<u8>>>,
    thread: Option<std::thread::JoinHandle<()>>,
}

impl Uplink {
    fn start(m: &HashMap<String, String>) -> Self {
        let (tx, rx) = std::sync::mpsc::channel::<Vec<u8>>();
        let thread = if m.contains_key("ws") {
            let base = m.get("url").cloned().unwrap_or_else(|| "http://127.0.0.1:8000".into()).trim_end_matches('/').to_string();
            let url = format!("{}/api/ingest/ws", base.replacen("https://", "wss://", 1).replacen("http://", "ws://", 1));
            let token = std::fs::read_to_string(m.get("token-file").expect("--token-file required")).expect("read token file").trim().to_string();
            let pkt_ms = num::<f64>(m, "packet-ms", 100.0);
            std::thread::spawn(move || ws_uplink(&url, &token, pkt_ms, rx))
        } else {
            let client = Client::new(m);
            let rtt = Duration::from_millis(num(m, "post-rtt-ms", 0));
            let max_batch: usize = num(m, "batch", 16);
            std::thread::spawn(move || {
                let (mut posts, mut packets) = (0u64, 0u64);
                while let Ok(first) = rx.recv() {
                    let mut body = first;
                    let mut n = 1;
                    while n < max_batch {
                        match rx.try_recv() {
                            Ok(p) => {
                                body.extend_from_slice(&p);
                                n += 1;
                            }
                            Err(_) => break,
                        }
                    }
                    if let Err(e) = client.upload(&body) {
                        eprintln!("upload: {e}");
                    }
                    posts += 1;
                    packets += n as u64;
                    std::thread::sleep(rtt);
                }
                eprintln!("uplink (POST): {posts} posts, {packets} packets ({:.1} per post)", packets as f64 / posts.max(1) as f64);
            })
        };
        Self { tx: Some(tx), thread: Some(thread) }
    }
    fn send(&self, packet: Vec<u8>) {
        if let Some(tx) = &self.tx {
            let _ = tx.send(packet);
        }
    }
    /// Send what is queued, then stop.
    fn finish(&mut self) {
        self.tx = None;
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}

type WsSocket = tungstenite::WebSocket<tungstenite::stream::MaybeTlsStream<std::net::TcpStream>>;

fn ws_connect(url: &str, token: &str) -> Result<WsSocket, String> {
    use tungstenite::client::IntoClientRequest;
    let mut req = url.into_client_request().map_err(|e| e.to_string())?;
    req.headers_mut().insert("Authorization", format!("Bearer {token}").parse().map_err(|_| "token".to_string())?);
    let (ws, _) = tungstenite::connect(req).map_err(|e| e.to_string())?;
    let t = Some(Duration::from_millis(2));
    match ws.get_ref() {
        tungstenite::stream::MaybeTlsStream::Plain(s) => s.set_read_timeout(t),
        tungstenite::stream::MaybeTlsStream::Rustls(s) => s.get_ref().set_read_timeout(t),
        _ => Ok(()),
    }
    .map_err(|e| e.to_string())?;
    Ok(ws)
}

/// Firmware 0.3.0's uplink, simplified: packets in order, each kept until an
/// `ack` covers it and resent after a reconnect; telemetry text every 2 s
/// (`uplink_transport`, `ring_age_ms`, `ws_rtt_ms`, `pkt_ms`); a WebSocket
/// ping every 10 s for the round trip; `cmd` messages printed and acked.
fn ws_uplink(url: &str, token: &str, pkt_ms: f64, rx: std::sync::mpsc::Receiver<Vec<u8>>) {
    use std::collections::VecDeque;
    use tungstenite::Message;
    // (boot, epoch, end frame, queued at, bytes); `sent` of them already sent on this connection.
    let mut queue: VecDeque<(u32, u32, u64, Instant, Vec<u8>)> = VecDeque::new();
    let mut sent = 0usize;
    let (mut acks, mut connects, mut failures, mut cmd_ack) = (0u64, 0u64, 0u64, 0u64);
    let mut rtt_ms: Option<f64> = None;
    let mut ws: Option<WsSocket> = None;
    let mut last_tel = Instant::now() - Duration::from_secs(10);
    let mut last_ping = Instant::now();
    let mut ping_at: Option<Instant> = None;
    let mut closing = false;
    let mut boot = 0u32;
    loop {
        // New packets (wait briefly when idle).
        match rx.recv_timeout(Duration::from_millis(if queue.len() > sent { 0 } else { 2 })) {
            Ok(p) => {
                if let Ok(h) = pacal_proto::packet::PacketHeader::parse(&p) {
                    boot = h.boot_id;
                    queue.push_back((h.boot_id, h.epoch, h.first_frame + h.frames as u64, Instant::now(), p));
                }
                while let Ok(p) = rx.try_recv() {
                    if let Ok(h) = pacal_proto::packet::PacketHeader::parse(&p) {
                        queue.push_back((h.boot_id, h.epoch, h.first_frame + h.frames as u64, Instant::now(), p));
                    }
                }
            }
            Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {}
            Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => closing = true,
        }
        if ws.is_none() {
            match ws_connect(url, token) {
                Ok(s) => {
                    connects += 1;
                    sent = 0; // resend everything not acknowledged
                    ws = Some(s);
                    eprintln!("uplink (ws): connected to {url}");
                }
                Err(e) => {
                    failures += 1;
                    eprintln!("uplink (ws): {e}");
                    if closing {
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(500));
                    continue;
                }
            }
        }
        let sock = ws.as_mut().unwrap();
        let mut broken = false;
        while sent < queue.len() {
            if sock.send(Message::Binary(queue[sent].4.clone().into())).is_err() {
                broken = true;
                break;
            }
            sent += 1;
        }
        if !broken && boot != 0 && last_tel.elapsed() >= Duration::from_secs(2) {
            last_tel = Instant::now();
            let age = queue.front().map(|q| q.3.elapsed().as_secs_f64() * 1e3).unwrap_or(0.0);
            let tel = serde_json::json!({"fw": "pacal-sim", "boot_id": boot, "run": true, "capturing": true, "cmd_ack": cmd_ack, "uplink_transport": "ws", "ws_connects": connects, "ws_failures": failures, "ws_rtt_ms": rtt_ms.map(|r| r.round()), "ring_used": queue.len(), "ring_age_ms": age.round(), "pkt_ms": pkt_ms});
            broken |= sock.send(Message::Text(tel.to_string().into())).is_err();
        }
        if !broken && last_ping.elapsed() >= Duration::from_secs(10) {
            last_ping = Instant::now();
            ping_at = Some(Instant::now());
            broken |= sock.send(Message::Ping(b"pacal-sim-rt".to_vec().into())).is_err();
        }
        // Everything that arrived.
        while !broken {
            match sock.read() {
                Ok(Message::Text(t)) => {
                    let v: serde_json::Value = serde_json::from_str(t.as_str()).unwrap_or_default();
                    match v["t"].as_str() {
                        Some("ack") => {
                            acks += 1;
                            let (b, e, f) = (v["boot_id"].as_u64().unwrap_or(0) as u32, v["epoch"].as_u64().unwrap_or(0) as u32, v["end_frame"].as_u64().unwrap_or(0));
                            // Free the newest packet of that epoch ending at or before end_frame, and all before it.
                            if let Some(i) = queue.iter().rposition(|q| (q.0, q.1) == (b, e) && q.2 <= f) {
                                queue.drain(..=i);
                                sent = sent.saturating_sub(i + 1);
                            }
                        }
                        Some("cmd") => {
                            eprintln!("uplink (ws): command {} (id {}) -- acknowledged, not acted on", v["name"], v["id"]);
                            cmd_ack = v["id"].as_u64().unwrap_or(0);
                            let _ = sock.send(Message::Text(serde_json::json!({"t": "cmd_ack", "id": cmd_ack, "result": "ok"}).to_string().into()));
                        }
                        Some("reject") => eprintln!("uplink (ws): packet rejected: {}", v["reason"]),
                        _ => {}
                    }
                }
                Ok(Message::Pong(_)) => {
                    if let Some(t) = ping_at.take() {
                        rtt_ms = Some(t.elapsed().as_secs_f64() * 1e3);
                    }
                }
                Ok(_) => {}
                Err(tungstenite::Error::Io(e)) if matches!(e.kind(), std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut) => break,
                Err(e) => {
                    eprintln!("uplink (ws): {e}");
                    broken = true;
                }
            }
        }
        if broken {
            ws = None;
            continue;
        }
        if closing && queue.is_empty() {
            let _ = sock.close(None);
            let _ = sock.flush();
            break;
        }
        if closing && last_tel.elapsed() > Duration::from_secs(5) {
            eprintln!("uplink (ws): {} packets never acknowledged", queue.len());
            break;
        }
    }
    eprintln!("uplink (ws): {connects} connects, {acks} acks, round trip {}", rtt_ms.map(|r| format!("{r:.1} ms")).unwrap_or("-".into()));
}

fn scene_from(m: &HashMap<String, String>, rng: &mut Rng) -> (Scene, Truth) {
    let mut truth = Truth::random(rng, num(m, "pos-sigma", 1.0), num(m, "delay-sigma", 5.0), 1.0);
    let probe = Scene::new(Truth::zero());
    let gauge = Gauge::new(&probe.geom);
    truth.delta_mm = gauge.project_positions(&truth.delta_mm);
    let mut scene = Scene::new(truth.clone());
    match m.get("table-z").map(String::as_str) {
        Some("none") => scene.room.table_z_mm = None,
        Some(z) => scene.room.table_z_mm = z.parse().ok(),
        None => scene.room.table_z_mm = Some(-400.0),
    }
    (scene, truth)
}

struct Planned {
    id: u64,
    emit_unix_us: f64,
    src: [f64; 3],
    az: f64,
    el: f64,
    reported: bool,
    done: bool,
    rendered: Option<Rendered>,
}

fn stream(m: &HashMap<String, String>) {
    let client = Client::new(m);
    let seed: u64 = num(m, "seed", 7);
    let mut rng = Rng(seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1);
    let (scene, truth) = scene_from(m, &mut rng);
    let calls: usize = num(m, "calls", 60);
    let interval: f64 = num(m, "interval", 1.5);
    let fast = m.contains_key("fast");
    let dist = dist_of(m.get("dist"));
    let call = CallSpec::default();
    let total_s = 2.0 + calls as f64 * interval + 4.0;
    // Fast mode simulates the recent past so every timestamp is <= now.
    let t0 = if fast { now_us() - (total_s + 5.0) * 1e6 } else { now_us() };
    let boot_id = ((rng.next_u64() ^ now_us() as u64) & 0xffff_ffff) as u32;
    let mut emu = DeviceEmu::new(boot_id, t0, num(m, "ppm", 35.0), seed).with_packet_frames(packet_frames(m));
    let surface = m.get("surface").and_then(|v| v.parse::<f64>().ok());
    let start = serde_json::json!({"t": "session_start", "temp_c": scene.temp_c, "call": call, "surface_mm": surface, "label": format!("simulator seed {seed}")});
    if let Err(e) = client.event(start.clone()) {
        eprintln!("session_start: {e}; stopping the running session and retrying");
        let _ = client.event(serde_json::json!({"t": "session_stop"}));
        std::thread::sleep(Duration::from_secs(12));
        client.event(start).expect("session_start");
    }
    let mut plan: Vec<Planned> = Vec::new();
    let mut t = 2.0;
    for k in 0..calls {
        let (az, el) = dist.sample(&mut rng);
        let range = 500.0 + 1500.0 * rng.u();
        plan.push(Planned { id: k as u64 + 1, emit_unix_us: t0 + t * 1e6, src: scene.source_at(az, el, range), az, el, reported: false, done: false, rendered: None });
        t += interval * (0.75 + 0.5 * rng.u());
    }
    let mut planner = FftPlanner::new();
    // Two input (48 kHz) frames per output frame: one packet per chunk.
    let chunk = emu.packet_frames * 2;
    let chunk_s = chunk as f64 / 48_000.0;
    let mut uplink = Uplink::start(m);
    let wall = Instant::now();
    let mut n_chunks = 0u64;
    let mut sent_bytes = 0usize;
    let mut raw_bytes = 0usize;
    let stop_at = t0 + total_s * 1e6;
    let mut stopped = false;
    loop {
        let c0 = (n_chunks * chunk as u64) as i64;
        let chunk_end_us = emu.time_of_input((c0 + chunk as i64) as f64);
        if chunk_end_us > stop_at + 3e6 {
            break;
        }
        // Like the device: a chunk's packets exist only once its last frame was captured.
        let target = if fast { (chunk_end_us - t0) / 1e6 / 10.0 } else { (chunk_end_us - t0) / 1e6 };
        let el = wall.elapsed().as_secs_f64();
        if target > el {
            std::thread::sleep(Duration::from_secs_f64(target - el));
        }
        for p in plan.iter_mut() {
            let es = emu.input_at(p.emit_unix_us);
            if !p.done && p.rendered.is_none() && es < (c0 + 3 * chunk as i64) as f64 {
                p.rendered = Some(render_call(&mut planner, &scene, &call, p.src, es));
            }
        }
        let active: Vec<&Rendered> = plan.iter().filter_map(|p| p.rendered.as_ref()).filter(|r| r.end() > c0 && r.start < c0 + chunk as i64).collect();
        let frames = mix(c0, chunk, &active, scene.noise_lsb, &mut rng);
        for pk in emu.feed(&frames) {
            sent_bytes += pk.len();
            uplink.send(pk);
        }
        raw_bytes += chunk / 2 * 16;
        n_chunks += 1;
        // Report emissions like a phone: up to +-20 ms sync error, 40 ms unreported output latency.
        for p in plan.iter_mut() {
            if !p.reported && p.emit_unix_us <= chunk_end_us {
                let reported = p.emit_unix_us - 40_000.0 + 20_000.0 * (2.0 * rng.u() - 1.0);
                if let Err(e) = client.event(serde_json::json!({"t": "emit", "id": p.id, "server_us": reported, "call": call})) {
                    eprintln!("emit {}: {e}", p.id);
                }
                p.reported = true;
            }
        }
        if !stopped && chunk_end_us > stop_at {
            let _ = client.event(serde_json::json!({"t": "session_stop"}));
            stopped = true;
        }
        // Free rendered calls that are done.
        for p in plan.iter_mut() {
            if p.rendered.as_ref().map_or(false, |r| r.end() < c0 - 48_000) {
                p.rendered = None;
                p.done = true;
            }
        }
    }
    uplink.finish();
    if !stopped {
        let _ = client.event(serde_json::json!({"t": "session_stop"}));
    }
    eprintln!(
        "streamed {:.0} s of audio in {:.1} s: {} kB sent ({:.0} kbit/s, x{:.2} vs raw 24 kHz)",
        n_chunks as f64 * chunk_s,
        wall.elapsed().as_secs_f64(),
        sent_bytes / 1000,
        sent_bytes as f64 * 8.0 / 1000.0 / (n_chunks as f64 * chunk_s),
        raw_bytes as f64 / sent_bytes.max(1) as f64
    );
    if let Some(f) = m.get("truth-out") {
        let dirs: Vec<_> = plan.iter().map(|p| serde_json::json!({"id": p.id, "az": p.az, "el": p.el})).collect();
        let v = serde_json::json!({"truth": truth, "temp_c": scene.temp_c, "calls": dirs, "table_z_mm": scene.room.table_z_mm});
        std::fs::write(f, serde_json::to_vec_pretty(&v).unwrap()).expect("write truth");
    }
}

fn follow(m: &HashMap<String, String>) {
    let seed: u64 = num(m, "seed", 11);
    let mut rng = Rng(seed | 1);
    let (scene, _truth) = scene_from(m, &mut rng);
    let minutes: f64 = num(m, "minutes", 10.0);
    // Audio is produced this far behind real time, so emits arrive before
    // their audio is synthesised.
    let lag_s = 2.0;
    let t0 = now_us() - lag_s * 1e6;
    // A fresh boot id per run, like esp_random() on the device.
    let boot_id = ((rng.next_u64() ^ now_us() as u64) & 0xffff_ffff) as u32;
    let mut emu = DeviceEmu::new(boot_id, t0, 20.0, seed);
    let mut planner = FftPlanner::new();
    // Network I/O on their own threads so request latency never stalls the audio clock.
    let (up_tx, up_rx) = std::sync::mpsc::channel::<Vec<u8>>();
    let uploader = Client::new(m);
    std::thread::spawn(move || {
        for body in up_rx {
            if let Err(e) = uploader.upload(&body) {
                eprintln!("upload: {e}");
            }
        }
    });
    let (ev_tx, ev_rx) = std::sync::mpsc::channel::<serde_json::Value>();
    let poller = Client::new(m);
    let end = Instant::now() + Duration::from_secs_f64(minutes * 60.0);
    std::thread::spawn(move || {
        let mut since = poller.emits(0).ok().and_then(|v| v["events"].as_array().and_then(|a| a.last().and_then(|e| e["seq"].as_u64()))).unwrap_or(0);
        while Instant::now() < end {
            if let Ok(v) = poller.emits(since) {
                for e in v["events"].as_array().cloned().unwrap_or_default() {
                    since = since.max(e["seq"].as_u64().unwrap_or(0));
                    if ev_tx.send(e).is_err() {
                        return;
                    }
                }
            }
            std::thread::sleep(Duration::from_millis(250));
        }
    });
    let mut renders: Vec<Rendered> = Vec::new();
    let chunk = 4800usize;
    let mut body = Vec::new();
    let mut n = 0u64;
    eprintln!("follow: streaming ({lag_s} s behind real time); calls from the phone page are rendered from random positions");
    while Instant::now() < end {
        let c0 = (n * chunk as u64) as i64;
        let chunk_end_us = emu.time_of_input((c0 + chunk as i64) as f64);
        while now_us() < chunk_end_us + lag_s * 1e6 {
            std::thread::sleep(Duration::from_millis(10));
        }
        while let Ok(e) = ev_rx.try_recv() {
            let call: CallSpec = serde_json::from_value(e["call"].clone()).unwrap_or_default();
            let actual = e["server_us"].as_f64().unwrap_or(0.0) + 30_000.0;
            let (az, el) = Dist::Full.sample(&mut rng);
            let src = scene.source_at(az, el, 500.0 + 1500.0 * rng.u());
            let es = emu.input_at(actual);
            if es < c0 as f64 {
                eprintln!("follow: emit {} arrived too late to render", e["id"]);
                continue;
            }
            eprintln!("follow: call {} from az {az:.0} el {el:.0}", e["id"]);
            renders.push(render_call(&mut planner, &scene, &call, src, es));
        }
        renders.retain(|r| r.end() > c0);
        let active: Vec<&Rendered> = renders.iter().collect();
        let frames = mix(c0, chunk, &active, scene.noise_lsb, &mut rng);
        for pk in emu.feed(&frames) {
            body.extend_from_slice(&pk);
        }
        n += 1;
        if n % 5 == 0 {
            let _ = up_tx.send(std::mem::take(&mut body));
        }
    }
    let _ = FS48;
}

/// Device stream for the Returns (probe) mode: calls at scheduled times, each
/// announced in the schedule file ~1 s before it plays (JSON lines:
/// id, emit_us, az, el, range_mm, call, planes).
fn probe_device(m: &HashMap<String, String>) {
    use std::io::Write;
    let seed: u64 = num(m, "seed", 5);
    let mut rng = Rng(seed | 1);
    let (mut scene, _truth) = scene_from(m, &mut rng);
    let cen = scene.geom.centroid();
    scene.room.planes.push(pacal_sim::synth::Plane::axis(2, cen[2] + 1300.0, 0.5));
    let calls: usize = num(m, "calls", 5);
    let every: f64 = num(m, "every", 3.0);
    let lag_s: f64 = num(m, "lag", 0.3);
    let sched_path = m.get("schedule").expect("--schedule FILE required").clone();
    let mut sched = std::fs::OpenOptions::new().create(true).append(true).open(&sched_path).expect("schedule file");
    let t0 = now_us() - lag_s * 1e6;
    let boot_id = ((rng.next_u64() ^ now_us() as u64) & 0xffff_ffff) as u32;
    let mut emu = DeviceEmu::new(boot_id, t0, 20.0, seed).with_packet_frames(packet_frames(m));
    let mut planner = FftPlanner::new();
    let call = CallSpec::default();
    let mut uplink = Uplink::start(m);
    let start = now_us();
    let mut plan: Vec<(f64, bool)> = (0..calls).map(|k| (start + (2.0 + every * k as f64) * 1e6, false)).collect();
    let end_us = start + (2.0 + every * calls as f64 + 2.0) * 1e6;
    let mut renders: Vec<Rendered> = Vec::new();
    // Half a packet per chunk (50 ms at the default 100 ms packets).
    let chunk = emu.packet_frames;
    let mut n = 0u64;
    eprintln!("probe-device: streaming {lag_s} s behind real time; {calls} calls every {every} s; schedule in {sched_path}");
    while now_us() < end_us {
        let c0 = (n * chunk as u64) as i64;
        let chunk_end_us = emu.time_of_input((c0 + chunk as i64) as f64);
        while now_us() < chunk_end_us + lag_s * 1e6 {
            std::thread::sleep(Duration::from_millis(5));
        }
        for (k, p) in plan.iter_mut().enumerate() {
            // Announce ~1 s ahead (like the phone, which reports a call before it plays), then render.
            if !p.1 && now_us() > p.0 - 1e6 {
                p.1 = true;
                let (az, el) = Dist::Full.sample(&mut rng);
                let r = 700.0 + 800.0 * rng.u();
                let src = scene.source_at(az, el, r);
                let line = serde_json::json!({"id": 1000 + k as u64, "emit_us": p.0, "az": az, "el": el, "range_mm": r, "call": call, "planes": scene.room.planes, "wall_x_mm": scene.room.wall_x_mm, "table_z_mm": scene.room.table_z_mm});
                writeln!(sched, "{line}").unwrap();
                sched.flush().unwrap();
                eprintln!("probe-device: call {} at az {az:.0} el {el:.0} r {r:.0} mm", 1000 + k);
                renders.push(render_call(&mut planner, &scene, &call, src, emu.input_at(p.0)));
            }
        }
        renders.retain(|r| r.end() > c0);
        let active: Vec<&Rendered> = renders.iter().collect();
        let frames = mix(c0, chunk, &active, scene.noise_lsb, &mut rng);
        for pk in emu.feed(&frames) {
            uplink.send(pk);
        }
        n += 1;
    }
    uplink.finish();
    std::thread::sleep(Duration::from_millis(500));
}

fn compare(m: &HashMap<String, String>) {
    let t: serde_json::Value = serde_json::from_slice(&std::fs::read(m.get("truth").expect("--truth")).unwrap()).unwrap();
    let r: serde_json::Value = serde_json::from_slice(&std::fs::read(m.get("result").expect("--result")).unwrap()).unwrap();
    let truth: Truth = serde_json::from_value(t["truth"].clone()).unwrap();
    let mean_d = truth.delay_us.iter().sum::<f64>() / 8.0;
    let mics = r["solution"]["mics"].as_array().expect("result mics");
    let (mut sp, mut sd, mut within) = (0.0, 0.0, 0);
    println!("port | true dx dy dz (mm) | est dx dy dz (mm) | err (mm) | true/est delay (us) | sigma");
    for mm in mics {
        let ch = mm["channel"].as_u64().unwrap() as usize;
        let d = &mm["delta_mm"];
        let s = &mm["sigma_mm"];
        let mut e = [0.0; 3];
        for k in 0..3 {
            e[k] = d[k].as_f64().unwrap() - truth.delta_mm[ch][k];
            sp += e[k] * e[k];
            if e[k].abs() <= 1.96 * s[k].as_f64().unwrap() {
                within += 1;
            }
        }
        let de = mm["delay_us"].as_f64().unwrap() - (truth.delay_us[ch] - mean_d);
        sd += de * de;
        if de.abs() <= 1.96 * mm["sigma_delay_us"].as_f64().unwrap() {
            within += 1;
        }
        println!(
            "{} | {:+.3} {:+.3} {:+.3} | {:+.3} {:+.3} {:+.3} | {:.3} | {:+.2} / {:+.2} | {:.3} mm {:.2} us",
            mm["port"].as_str().unwrap(),
            truth.delta_mm[ch][0],
            truth.delta_mm[ch][1],
            truth.delta_mm[ch][2],
            d[0].as_f64().unwrap(),
            d[1].as_f64().unwrap(),
            d[2].as_f64().unwrap(),
            (e[0] * e[0] + e[1] * e[1] + e[2] * e[2]).sqrt(),
            truth.delay_us[ch] - mean_d,
            mm["delay_us"].as_f64().unwrap(),
            s[0].as_f64().unwrap().max(s[1].as_f64().unwrap()).max(s[2].as_f64().unwrap()),
            mm["sigma_delay_us"].as_f64().unwrap()
        );
    }
    println!(
        "position error RMS {:.3} mm, delay error RMS {:.2} us, {}/32 within 1.96 sigma, calls used {}, verdict {}",
        (sp / 24.0).sqrt(),
        (sd / 8.0).sqrt(),
        within,
        r["solution"]["n_calls_used"],
        r["coverage"]["verdict"]
    );
}
