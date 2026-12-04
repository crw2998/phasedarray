//! WebSocket ingest against the real router on an ephemeral port: a
//! simulated device (`DeviceEmu`, 20 ms packets, paced in real time) and a
//! phone WebSocket.
//!
//! * acks while data flows, resends after a reconnect and old-epoch packets
//!   are harmless, rejects, ping/pong, telemetry text;
//! * remote commands pushed at once (and on connect; POST path unchanged);
//! * `levels` cadence, and event-driven detection timing for a Returns probe
//!   and a calibration call (early result, then the final pass).

use crate::auth::Auth;
use crate::state::{now_us, Shared, State};
use crate::{router, spawn_loops, App};
use futures_util::stream::SplitSink;
use futures_util::{SinkExt, StreamExt};
use pacal_core::signals::CallSpec;
use pacal_sim::device::DeviceEmu;
use pacal_sim::synth::{mix, render_call, Rendered, Rng, Scene, Truth};
use rustfft::FftPlanner;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::sync::mpsc::UnboundedReceiver;
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{MaybeTlsStream, WebSocketStream};

type Ws = WebSocketStream<MaybeTlsStream<tokio::net::TcpStream>>;

struct Harness {
    addr: SocketAddr,
    st: Shared,
    token: String,
    dir: PathBuf,
}

async fn start() -> Harness {
    let dir = std::env::temp_dir().join(format!("pacal-ws-test-{}", crate::auth::random_token(4)));
    // dev_no_auth only opens the phone side (no cookie); the device token is always checked.
    let auth = Arc::new(Auth::load(&dir, true, vec![]).unwrap());
    let (_, token) = auth.create_token("sim-ws");
    let (st, _rx) = State::new(dir.clone());
    let st: Shared = Arc::new(Mutex::new(st));
    let (probes, datasets) = spawn_loops(&st);
    let app = App { st: st.clone(), auth, origin: "http://127.0.0.1".into(), oidc: None, pkce: Arc::new(Mutex::new(HashMap::new())), probes, datasets };
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move { axum::serve(listener, router(app)).await.unwrap() });
    Harness { addr, st, token, dir }
}

/// A WebSocket client: the send half, and everything received (with its arrival instant).
struct Conn {
    tx: SplitSink<Ws, Message>,
    rx: UnboundedReceiver<(Instant, Message)>,
}

async fn connect(url: String, headers: &[(&'static str, String)]) -> Conn {
    let mut req = url.into_client_request().unwrap();
    for (k, v) in headers {
        req.headers_mut().insert(*k, v.parse().unwrap());
    }
    let (ws, _) = tokio_tungstenite::connect_async(req).await.expect("connect");
    let (tx, mut stream) = ws.split();
    let (qtx, rx) = tokio::sync::mpsc::unbounded_channel();
    tokio::spawn(async move {
        while let Some(Ok(m)) = stream.next().await {
            if qtx.send((Instant::now(), m)).is_err() {
                break;
            }
        }
    });
    Conn { tx, rx }
}

async fn device(h: &Harness) -> Conn {
    connect(format!("ws://{}/api/ingest/ws", h.addr), &[("authorization", format!("Bearer {}", h.token))]).await
}

async fn phone(h: &Harness) -> Conn {
    connect(format!("ws://{}/ws", h.addr), &[("origin", "http://127.0.0.1".into())]).await
}

impl Conn {
    async fn bin(&mut self, b: &[u8]) {
        self.tx.send(Message::Binary(b.to_vec().into())).await.unwrap();
    }
    async fn text(&mut self, v: Value) {
        self.tx.send(Message::Text(v.to_string().into())).await.unwrap();
    }
    /// The next JSON text message with `t` == `kind` (others are dropped).
    async fn want(&mut self, kind: &str, within: Duration) -> Option<(Instant, Value)> {
        let end = tokio::time::Instant::now() + within;
        loop {
            let (at, m) = tokio::time::timeout_at(end, self.rx.recv()).await.ok()??;
            if let Message::Text(t) = m {
                let v: Value = serde_json::from_str(t.as_str()).unwrap();
                if v["t"] == kind {
                    return Some((at, v));
                }
            }
        }
    }
    /// Text messages received so far (non-blocking).
    fn drain(&mut self) -> Vec<(Instant, Value)> {
        let mut out = Vec::new();
        while let Ok((at, m)) = self.rx.try_recv() {
            if let Message::Text(t) = m {
                out.push((at, serde_json::from_str(t.as_str()).unwrap()));
            }
        }
        out
    }
}

/// Plain HTTP/1.1 request to the test server; (status, JSON body).
async fn http(addr: SocketAddr, method: &str, path: &str, headers: &[(&str, String)], body: &str) -> (u16, Value) {
    let mut s = tokio::net::TcpStream::connect(addr).await.unwrap();
    let mut req = format!("{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n", body.len());
    for (k, v) in headers {
        req.push_str(&format!("{k}: {v}\r\n"));
    }
    req.push_str("\r\n");
    req.push_str(body);
    s.write_all(req.as_bytes()).await.unwrap();
    let mut resp = Vec::new();
    s.read_to_end(&mut resp).await.unwrap();
    let text = String::from_utf8_lossy(&resp);
    let status: u16 = text.split(' ').nth(1).and_then(|c| c.parse().ok()).unwrap_or(0);
    let body = text.split("\r\n\r\n").nth(1).unwrap_or("");
    // Responses are small and not chunked except for this framing.
    let json_start = body.find('{').unwrap_or(0);
    let json_end = body.rfind('}').map(|i| i + 1).unwrap_or(body.len());
    (status, serde_json::from_str(&body[json_start..json_end]).unwrap_or(Value::Null))
}

/// A device paced in real time: input chunks of 2 x packet frames (48 kHz),
/// each sent as soon as its last frame's true time has passed.
struct Dev {
    emu: DeviceEmu,
    rng: Rng,
    scene: Scene,
    renders: Vec<Rendered>,
    chunk: usize,
    k: i64,
}

impl Dev {
    fn new(t0: f64, packet_frames: usize) -> Self {
        let mut scene = Scene::new(Truth::zero());
        scene.room.table_z_mm = None;
        scene.room.wall_x_mm = None;
        Self { emu: DeviceEmu::new(0x5157_0001, t0, 20.0, 9).with_packet_frames(packet_frames), rng: Rng(17), scene, renders: Vec::new(), chunk: packet_frames * 2, k: 0 }
    }
    /// Render a call emitted at true time `emit_us`.
    fn call_at(&mut self, emit_us: f64, az: f64, el: f64) {
        let mut planner = FftPlanner::new();
        let src = self.scene.source_at(az, el, 900.0);
        let at = self.emu.input_at(emit_us);
        self.renders.push(render_call(&mut planner, &self.scene, &CallSpec::default(), src, at));
    }
    /// The next chunk's packets once its time has come: (packets, true time of its end).
    async fn next(&mut self) -> (Vec<Vec<u8>>, f64) {
        let c0 = self.k * self.chunk as i64;
        let end_us = self.emu.time_of_input((c0 + self.chunk as i64) as f64);
        let wait = end_us - now_us();
        if wait > 0.0 {
            tokio::time::sleep(Duration::from_micros(wait as u64)).await;
        }
        let active: Vec<&Rendered> = self.renders.iter().filter(|r| r.end() > c0 && r.start < c0 + self.chunk as i64).collect();
        let frames = mix(c0, self.chunk, &active, self.scene.noise_lsb, &mut self.rng);
        self.k += 1;
        (self.emu.feed(&frames), end_us)
    }
}

fn diag(h: &Harness) -> Value {
    let st = h.st.lock().unwrap();
    st.device.diag.view(now_us())
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn ws_ingest_acks_resends_epochs_and_rejects() {
    let h = start().await;
    // No token: refused before the upgrade.
    let r = tokio_tungstenite::connect_async(format!("ws://{}/api/ingest/ws", h.addr)).await;
    match r {
        Err(tokio_tungstenite::tungstenite::Error::Http(resp)) => assert_eq!(resp.status(), 401),
        other => panic!("expected 401, got {:?}", other.map(|_| ())),
    }

    let mut dev = Dev::new(now_us(), 480);
    let mut conn = device(&h).await;
    // 1.5 s of 20 ms packets, real time.
    let mut sent: Vec<Vec<u8>> = Vec::new();
    let mut send_times = Vec::new();
    while dev.emu.frames_out < 36_000 {
        let (pk, _) = dev.next().await;
        for p in pk {
            conn.bin(&p).await;
            send_times.push(Instant::now());
            sent.push(p);
        }
    }
    let (last_ack_at, last) = loop {
        let (at, v) = conn.want("ack", Duration::from_secs(2)).await.expect("ack after the last packet");
        if v["end_frame"] == dev.emu.frames_out {
            break (at, v);
        }
    };
    assert_eq!(last["boot_id"], dev.emu.boot_id);
    assert_eq!(last["epoch"], 0);
    assert!(last_ack_at.duration_since(*send_times.last().unwrap()) < Duration::from_millis(250));
    let n1 = sent.len();
    assert!(n1 >= 74, "{n1} packets");
    {
        let st = h.st.lock().unwrap();
        let s = st.device.stream.as_ref().unwrap();
        assert_eq!(s.end_frame, dev.emu.frames_out);
        assert_eq!(s.packets as usize, n1);
        assert!(s.gaps.is_empty());
    }
    let v = diag(&h);
    assert_eq!(v["server"]["transport"], "ws");
    assert_eq!(v["server"]["ws"]["packets"], n1);
    // Packet age is measured (device clock -> server), small in this setup.
    let age = &v["latency"]["packet_age_ms"];
    assert!(age["n"].as_u64().unwrap() >= 50 && age["p90"].as_f64().unwrap() < 100.0, "{age}");
    eprintln!("packet age over WS, 20 ms packets, localhost: {age}");

    // Ack cadence while data flows: check with a second burst, recording every ack.
    let mut acks = Vec::new();
    let t_burst = Instant::now();
    for _ in 0..40 {
        let (pk, _) = dev.next().await;
        for p in pk {
            conn.bin(&p).await;
            sent.push(p);
        }
        acks.extend(conn.drain().into_iter().filter(|m| m.1["t"] == "ack").map(|m| m.0));
    }
    let burst_end = Instant::now();
    let mut prev = t_burst;
    for a in acks.iter().filter(|a| **a <= burst_end) {
        assert!(a.duration_since(prev) <= Duration::from_millis(250), "ack gap {:?}", a.duration_since(prev));
        prev = *a;
    }
    assert!(burst_end.duration_since(prev) <= Duration::from_millis(250));
    assert!(acks.len() >= 5, "{} acks in 0.8 s", acks.len());

    // Reconnect: the server says what it holds; a resend of the last 10 packets is harmless.
    drop(conn);
    tokio::time::sleep(Duration::from_millis(100)).await;
    let mut conn = device(&h).await;
    let (_, hello) = conn.want("ack", Duration::from_secs(1)).await.expect("ack on connect");
    assert_eq!(hello["end_frame"], dev.emu.frames_out);
    let dup0 = diag(&h)["server"]["dup_packets"].as_u64().unwrap();
    let n_before = sent.len();
    for p in sent[n_before - 10..].to_vec() {
        conn.bin(&p).await;
    }
    for _ in 0..10 {
        let (pk, _) = dev.next().await;
        for p in pk {
            conn.bin(&p).await;
            sent.push(p);
        }
    }
    let end0 = dev.emu.frames_out;
    loop {
        let (_, v) = conn.want("ack", Duration::from_secs(2)).await.expect("ack");
        if v["end_frame"] == end0 {
            break;
        }
    }
    {
        let st = h.st.lock().unwrap();
        let s = st.device.stream.as_ref().unwrap();
        assert_eq!(s.end_frame, end0);
        assert_eq!(s.packets as usize, sent.len());
        assert!(s.gaps.is_empty());
        assert_eq!(st.device.diag.dup_packets - dup0, 10);
    }

    // A new capture epoch, then a late resend of an old-epoch packet: ignored,
    // and acked for its own epoch before the current stream's ack.
    dev.emu.epoch = 1;
    dev.emu.frames_out = 0;
    for _ in 0..10 {
        let (pk, _) = dev.next().await;
        for p in pk {
            conn.bin(&p).await;
        }
    }
    conn.bin(&sent[sent.len() - 3]).await;
    let mut seen = Vec::new();
    while seen.len() < 6 {
        let Some((_, v)) = conn.want("ack", Duration::from_secs(2)).await else { break };
        seen.push((v["epoch"].as_u64().unwrap(), v["end_frame"].as_u64().unwrap()));
        if seen.contains(&(0, end0)) && v["epoch"] == 1 {
            break;
        }
    }
    let i_old = seen.iter().position(|a| *a == (0, end0)).unwrap_or_else(|| panic!("old epoch acked: {seen:?}"));
    assert!(seen[i_old + 1..].iter().any(|a| *a == (1, dev.emu.frames_out)), "{seen:?}");
    {
        let st = h.st.lock().unwrap();
        let s = st.device.stream.as_ref().unwrap();
        assert_eq!((s.epoch, s.end_frame), (1, dev.emu.frames_out));
        assert_eq!(st.device.diag.view(now_us())["server"]["epochs_total"], 2);
    }

    // Rejects: garbage, and a packet whose payload is corrupt (its header still says where it was).
    conn.bin(&[0xab; 100]).await;
    let (_, r1) = conn.want("reject", Duration::from_secs(1)).await.expect("reject");
    assert!(r1["boot_id"].is_null() && r1["reason"].as_str().unwrap().contains("BadMagic"), "{r1}");
    let (pk, _) = dev.next().await;
    let mut bad = pk[0].clone();
    let n = bad.len();
    bad[n - 1] ^= 0x55;
    conn.bin(&bad).await;
    let (_, r2) = conn.want("reject", Duration::from_secs(1)).await.expect("reject");
    assert_eq!(r2["boot_id"], dev.emu.boot_id);
    assert_eq!(r2["epoch"], 1);
    assert_eq!(r2["first_frame"], dev.emu.frames_out - 480);
    assert!(r2["reason"].as_str().unwrap().contains("Crc"), "{r2}");
    let v = diag(&h);
    assert_eq!(v["server"]["ws"]["rejected"], 2);
    assert!(v["server"]["last_reject"]["error"].as_str().unwrap().contains("Crc"));

    // WebSocket ping (the firmware's RTT probe): the pong echoes the payload.
    conn.tx.send(Message::Ping(b"rtt-12bytes!".to_vec().into())).await.unwrap();
    let end = tokio::time::Instant::now() + Duration::from_secs(1);
    let pong = loop {
        match tokio::time::timeout_at(end, conn.rx.recv()).await {
            Ok(Some((_, Message::Pong(p)))) => break Some(p),
            Ok(Some(_)) => continue,
            _ => break None,
        }
    };
    assert_eq!(pong.as_deref(), Some(&b"rtt-12bytes!"[..]));

    // Telemetry as text; an unknown type is answered with an error.
    conn.text(json!({"fw": "0.3.0", "boot_id": dev.emu.boot_id, "run": true, "capturing": true, "cmd_ack": 0, "uplink_transport": "ws", "ws_rtt_ms": 41, "ring_age_ms": 35, "pkt_ms": 20})).await;
    conn.text(json!({"t": "bogus"})).await;
    let (_, e) = conn.want("error", Duration::from_secs(1)).await.expect("error reply");
    assert!(e["error"].as_str().unwrap().contains("bogus"));
    let v = diag(&h);
    assert_eq!(v["telemetry"]["data"]["uplink_transport"], "ws");
    assert_eq!(v["telemetry"]["data"]["ws_rtt_ms"], 41);
    assert!(v["telemetry"]["data"].get("t").is_none());
    let _ = std::fs::remove_dir_all(&h.dir);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn commands_are_pushed_at_once() {
    let h = start().await;
    let mut conn = device(&h).await;
    tokio::time::sleep(Duration::from_millis(50)).await;
    // Queue from the web app; the device WebSocket gets it at once.
    let t = Instant::now();
    let (code, r) = http(h.addr, "POST", "/api/device/command", &[("Origin", "http://127.0.0.1".into())], r#"{"cmd":"start"}"#).await;
    assert_eq!(code, 200, "{r}");
    let (at, c) = conn.want("cmd", Duration::from_secs(1)).await.expect("cmd pushed");
    let delay = at.duration_since(t);
    eprintln!("command pushed {} ms after the web app's request", delay.as_millis());
    assert!(delay < Duration::from_millis(150), "{delay:?}");
    assert_eq!(c["id"], r["id"]);
    assert_eq!(c["name"], "start");
    // Acknowledged by a cmd_ack text message: no longer pending, outcome shown.
    conn.text(json!({"t": "cmd_ack", "id": c["id"], "result": "ok"})).await;
    tokio::time::sleep(Duration::from_millis(100)).await;
    let v = diag(&h);
    assert!(v["command"]["pending"].is_null(), "{}", v["command"]);
    assert_eq!(v["command"]["last"]["outcome"], "ok");

    // Queued while the device is away: delivered when it connects.
    drop(conn);
    tokio::time::sleep(Duration::from_millis(100)).await;
    let (_, r2) = http(h.addr, "POST", "/api/device/command", &[("Origin", "http://127.0.0.1".into())], r#"{"cmd":"stop"}"#).await;
    let mut conn = device(&h).await;
    let (_, c2) = conn.want("cmd", Duration::from_secs(1)).await.expect("pending cmd on connect");
    assert_eq!(c2["id"], r2["id"]);
    // Telemetry without the ack: sent again (the device runs each id once).
    conn.text(json!({"run": true, "cmd_ack": c["id"]})).await;
    let (_, c3) = conn.want("cmd", Duration::from_secs(1)).await.expect("cmd again");
    assert_eq!(c3["id"], r2["id"]);
    // POST devices (firmware 0.2.5) still get it in the telemetry response.
    let (code, t) = http(h.addr, "POST", "/api/ingest/status", &[("Authorization", format!("Bearer {}", h.token))], r#"{"run":true,"cmd_ack":0}"#).await;
    assert_eq!(code, 200);
    assert_eq!(t["cmd"]["id"], r2["id"]);
    assert_eq!(t["cmd"]["name"], "stop");
    // Telemetry with the ack clears it.
    conn.text(json!({"run": false, "cmd_ack": c2["id"], "cmd_result": "ok"})).await;
    tokio::time::sleep(Duration::from_millis(100)).await;
    assert!(diag(&h)["command"]["pending"].is_null());
    assert!(diag(&h)["server"]["ws"]["cmd_pushes"].as_u64().unwrap() >= 3);
    let _ = std::fs::remove_dir_all(&h.dir);
}

/// Real time, 20 ms packets over the WebSocket: level meters at <= 20 Hz; a
/// Returns probe and a calibration call answered soon after the call ends,
/// before the stream even covers the old fixed window (emit + 0.5 s).
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn levels_and_event_driven_detection_timing() {
    let h = start().await;
    let mut ph = phone(&h).await;
    let mut conn = device(&h).await;
    let t0 = now_us() + 50_000.0;
    let mut dev = Dev::new(t0, 480);
    let call = CallSpec::default();
    let dur_us = call.duration() * 1e6;
    let t_probe = t0 + 1.2e6;
    let t_emit = t0 + 3.4e6;
    dev.call_at(t_probe, 100.0, 40.0);
    dev.call_at(t_emit, 220.0, 30.0);
    // The phone reports both 30 ms early (output latency), ahead of the sound.
    let (mut probe_sent, mut start_sent, mut emit_sent) = (false, false, false);
    // (send instant, true time of the packet's last frame)
    let mut log: Vec<(Instant, f64)> = Vec::new();
    while dev.emu.time_of_input((dev.k * dev.chunk as i64) as f64) < t0 + 4.6e6 {
        let (pk, end_us) = dev.next().await;
        for p in pk {
            conn.bin(&p).await;
            log.push((Instant::now(), end_us));
        }
        if !probe_sent && end_us > t_probe - 0.3e6 {
            ph.text(json!({"t": "probe", "id": 77, "server_us": t_probe - 30_000.0, "call": call, "temp_c": 21.0, "geometry": "nominal"})).await;
            probe_sent = true;
        }
        if !start_sent && end_us > t_emit - 0.8e6 {
            ph.text(json!({"t": "start", "temp_c": 21.0, "call": call, "label": "ws test"})).await;
            start_sent = true;
        }
        if !emit_sent && end_us > t_emit - 0.2e6 {
            ph.text(json!({"t": "emit", "id": 5, "server_us": t_emit - 30_000.0, "call": call})).await;
            emit_sent = true;
        }
    }
    tokio::time::sleep(Duration::from_millis(600)).await;
    let msgs = ph.drain();
    // Instant at which the device sent the packet completing true time `us`.
    let sent_at = |us: f64| log.iter().find(|(_, e)| *e >= us).map(|x| x.0);
    // Instants to wall-clock (unix) us: the device emulator's true time is this machine's clock.
    let (ref_i, ref_us) = (Instant::now(), now_us());
    let to_true = |at: Instant| ref_us - ref_i.duration_since(at).as_secs_f64() * 1e6;

    // Levels: up to 20 Hz while audio flows.
    let lv: Vec<Instant> = msgs.iter().filter(|m| m.1["t"] == "levels").map(|m| m.0).collect();
    assert!(lv.len() > 40, "{} levels messages", lv.len());
    let span = lv.last().unwrap().duration_since(lv[0]).as_secs_f64();
    let rate = (lv.len() - 1) as f64 / span;
    let min_gap = lv.windows(2).map(|w| w[1].duration_since(w[0])).min().unwrap();
    eprintln!("levels: {} messages, {rate:.1} Hz, shortest interval {} ms", lv.len(), min_gap.as_millis());
    assert!((14.0..=20.5).contains(&rate), "levels rate {rate}");
    // The server spaces them >= 50 ms apart (the phone sees delivery jitter on top).
    let srv = diag(&h)["latency"]["levels_interval_ms"].clone();
    assert!(srv["min"].as_f64().unwrap() >= 45.0 && srv["p50"].as_f64().unwrap() <= 60.0, "{srv}");
    let first_lv = msgs.iter().find(|m| m.1["t"] == "levels").unwrap();
    assert_eq!(first_lv.1["levels_dbfs"].as_array().unwrap().len(), 8);

    // The probe: result soon after the call ends.
    let (pr_at, pr) = msgs.iter().find(|m| m.1["t"] == "probe_result").cloned().expect("probe result");
    assert_eq!(pr["id"], 77);
    assert_eq!(pr["accepted"], true, "{:?}", pr["reject"]);
    let probe_ms = (to_true(pr_at) - (t_probe + dur_us + 2600.0)) / 1000.0;
    eprintln!("probe result {probe_ms:.0} ms after the call ended (compute {} ms)", pr["compute_ms"]);
    // Target 0.4-0.7 s; the views' compute (~0.35-0.45 s here) dominates.
    assert!(probe_ms < 900.0, "{probe_ms}");

    // The calibration call: an early (provisional) detection, then the final pass.
    let dets: Vec<&(Instant, Value)> = msgs.iter().filter(|m| m.1["t"] == "detection" || m.1["t"] == "detection_final").collect();
    let (d_at, d) = dets.first().copied().expect("detection").clone();
    assert_eq!(d["t"], "detection");
    assert_eq!(d["provisional"], true);
    assert_eq!(d["ok"], true, "{:?}", d["reject"]);
    let det_ms = (to_true(d_at) - (t_emit + dur_us + 2600.0)) / 1000.0;
    eprintln!("early detection {det_ms:.0} ms after the call ended");
    assert!(det_ms < 450.0, "{det_ms}");
    let old_window_end = sent_at(t_emit - 30_000.0 + 0.45e6 + dur_us).expect("stream covered the old window");
    assert!(d_at < old_window_end, "detection only after the old window was covered");
    let fin = dets.iter().find(|m| m.0 > d_at).expect("final pass");
    assert!(fin.1["t"] == "detection_final" || fin.1.get("provisional").is_none(), "{}", fin.1);
    assert_eq!(fin.1["id"], d["id"]);
    {
        let st = h.st.lock().unwrap();
        let s = st.session.as_ref().unwrap();
        assert_eq!(s.detections.len(), 1);
        assert!(!s.detections[0].provisional && s.detections[0].ok);
    }
    // Diagnostics carry all of it.
    let v = diag(&h);
    let l = &v["latency"];
    eprintln!("diag latency: {l}");
    assert_eq!(l["calls_ms"]["n"], 1);
    assert_eq!(l["probes_ms"]["n"], 1);
    assert!(l["packet_age_ms"]["n"].as_u64().unwrap() > 100);
    assert!(l["levels_hz"].as_f64().unwrap() <= 20.5);
    assert_eq!(l["calls_early_changed"], 0);
    let _ = std::fs::remove_dir_all(&h.dir);
}
