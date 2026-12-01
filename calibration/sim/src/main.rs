//! pacal-sim: phased-array calibration simulator.
//!
//!   pacal-sim eval    [--calls N] [--dist D] [--trials T] [--seed S] [--table-z MM|none] [--guard MM] [--noise LSB] [--level LSB] [--jitter US] [--json]
//!   pacal-sim sweep   [--trials T] [--table-z MM|none] [--jitter US]  (study table: calls x direction spread)
//!   pacal-sim stream  --url URL --token-file F [--calls N] [--interval S] [--fast] [--seed S] [--dist D] [--table-z MM|none] [--surface MM] [--truth-out F]
//!   pacal-sim follow  --url URL --token-file F [--minutes M] [--seed S]   (renders calls for a real phone page)
//!   pacal-sim compare --truth F --result F
//!
//! D: full | ring | high | low | oneside.

use pacal_core::geometry::Gauge;
use pacal_core::signals::CallSpec;
use pacal_sim::device::DeviceEmu;
use pacal_sim::eval::{run_trial, Dist, EvalConfig, EvalResult};
use pacal_sim::synth::{mix, render_call, Rendered, Rng, Scene, Truth, FS48};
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
    if m.get("no-wall").is_some() {
        c.room.wall_x_mm = None;
    }
    c.guard_height_mm = m.get("guard").and_then(|v| v.parse().ok());
    c.noise_lsb = num(m, "noise", c.noise_lsb);
    c.level_lsb_at_1m = num(m, "level", c.level_lsb_at_1m);
    c.pos_sigma_mm = num(m, "pos-sigma", c.pos_sigma_mm);
    c.delay_sigma_us = num(m, "delay-sigma", c.delay_sigma_us);
    c.jitter_us = num(m, "jitter", c.jitter_us);
    c
}

fn line(r: &EvalResult) -> String {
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
        _ => {
            eprintln!("usage: see the top of sim/src/main.rs (eval | sweep | stream | follow | compare)");
            std::process::exit(2);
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
    let mut emu = DeviceEmu::new(boot_id, t0, num(m, "ppm", 35.0), seed);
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
    let chunk = 4800usize;
    let mut body = Vec::new();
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
        for p in plan.iter_mut() {
            let es = emu.input_at(p.emit_unix_us);
            if !p.done && p.rendered.is_none() && es < (c0 + 3 * chunk as i64) as f64 {
                p.rendered = Some(render_call(&mut planner, &scene, &call, p.src, es));
            }
        }
        let active: Vec<&Rendered> = plan.iter().filter_map(|p| p.rendered.as_ref()).filter(|r| r.end() > c0 && r.start < c0 + chunk as i64).collect();
        let frames = mix(c0, chunk, &active, scene.noise_lsb, &mut rng);
        for pk in emu.feed(&frames) {
            body.extend_from_slice(&pk);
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
        if n_chunks % 10 == 0 && !body.is_empty() {
            match client.upload(&body) {
                Ok(_) => {}
                Err(e) => eprintln!("upload: {e}"),
            }
            sent_bytes += body.len();
            body.clear();
        }
        if !stopped && chunk_end_us > stop_at {
            let _ = client.event(serde_json::json!({"t": "session_stop"}));
            stopped = true;
        }
        let target = if fast { (chunk_end_us - t0) / 1e6 / 10.0 } else { (chunk_end_us - t0) / 1e6 };
        let el = wall.elapsed().as_secs_f64();
        if target > el {
            std::thread::sleep(Duration::from_secs_f64(target - el));
        }
        // Free rendered calls that are done.
        for p in plan.iter_mut() {
            if p.rendered.as_ref().map_or(false, |r| r.end() < c0 - 48_000) {
                p.rendered = None;
                p.done = true;
            }
        }
    }
    if !body.is_empty() {
        let _ = client.upload(&body);
        sent_bytes += body.len();
    }
    if !stopped {
        let _ = client.event(serde_json::json!({"t": "session_stop"}));
    }
    eprintln!(
        "streamed {:.0} s of audio in {:.1} s: {} kB sent ({:.0} kbit/s, x{:.2} vs raw 24 kHz)",
        n_chunks as f64 * 0.1,
        wall.elapsed().as_secs_f64(),
        sent_bytes / 1000,
        sent_bytes as f64 * 8.0 / 1000.0 / (n_chunks as f64 * 0.1),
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
