//! Phased-array calibration server (`pacal-server`).
//!
//! Deployed as the microvms app `phasedarray-cal`:
//! https://phasedarray-cal.east.colewinstanley.com/
//!
//! Endpoints
//! * `GET  /api/ingest/ws`         device token; WebSocket uplink (firmware >= 0.3.0): binary
//!                                 messages = packets, text = telemetry; the server sends
//!                                 `ack`, `cmd` (pushed at once), `reject` (see ingest_ws.rs)
//! * `POST /api/ingest`            device token; body = concatenated packets (pacal-proto)
//! * `POST /api/ingest/events`     device token; JSON session_start / emit / session_stop
//!                                 (simulator, or a future calibration speaker)
//! * `GET  /api/ingest/events`     device token; recent phone emits (simulator follow mode)
//! * `POST /api/ingest/status`     device token; JSON telemetry report (supply, capture,
//!                                 uplink, Wi-Fi, memory, recent log lines); shown on the phone.
//!                                 The response carries a pending remote `cmd` {id, name}.
//! * `POST /api/device/command`    signed-in user, same origin; {"cmd": "start"|"stop"}
//! * `POST /api/settings/room-temp` signed-in user, same origin; {"room_c": f64}: sets the
//!                                 BMP388 self-heating offset (room - device reading)
//! * `GET  /`                      phone web app (static; data needs sign-in)
//! * `GET  /ws`                    phone WebSocket (session cookie + same Origin); besides the
//!                                 session messages it gets `levels` (meters, up to 20 Hz on new
//!                                 audio) and `device` (status + diagnostics, 1 Hz)
//! * `GET  /api/me`, `/api/sessions`, `/api/sessions/{id}/{file}`, `/api/tokens`
//! * `POST /auth/code` (access key), `GET /auth/login`, `GET /auth/callback/` (login.east OIDC), `POST /auth/logout`
//!
//! CLI (run against the data dir, e.g. PACAL_DATA_DIR=/mnt/agent/appdata/phasedarray-cal):
//! `token-add <label>` (device upload token), `access-key-add <label>` (web sign-in key),
//! `token-list`, `token-revoke <id>`. Each new secret is printed once to stdout; only its hash is stored.
//! * `GET  /firmware/{file}`       prebuilt firmware images (pacal-firmware-merged.bin, ...)
//! * `GET  /healthz`
//! * Returns mode (single-chirp probes, no session): WebSocket `probe`, `probe_get`, `probe_list`,
//!   `probe_motion`, `probe_motion_bias`, `probe_motion_bias_clear`, `probe_still`
//!   -> `probe_ack`, `probe_result`, `probe_error`, `probe_list`, `probe_motion`, `probe_motion_bias`
//!   (see returns.rs); `GET /returns.js`.
//! * Dataset screen (real recordings of randomized bird-like calls labelled by reference
//!   chirps, no session): WebSocket `dataset_list`, `dataset_get`, `dataset_save`,
//!   `dataset_plan`, `dataset_emits` -> `dataset_list`, `dataset_info`, `dataset_plan`,
//!   `dataset_ack`, `dataset_result`, `dataset_error` (see dataset.rs); `GET /dataset.js`;
//!   `GET /api/datasets/{name}/archive.tar` (signed-in user) downloads a dataset.

mod auth;
// Dataset screen: capture and storage (the evaluation methods are in the pacal-dataset crate).
mod dataset;
mod diag;
mod ingest_ws;
mod latency;
mod state;
mod stream;
mod writer;
// Returns mode (single-chirp echogram / correlogram / SRP views).
// Returns mode's Motion view: stationary-bias calibration.
mod motion_bias;
mod returns;
mod returns_model;

use auth::{Auth, Oidc, PKCE_COOKIE};
use axum::body::Bytes;
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::{DefaultBodyLimit, Path, Query, State as AxState};
use axum::http::{header, HeaderMap, StatusCode};
use axum::response::{Html, IntoResponse, Redirect, Response};
use axum::routing::{delete, get, post};
use axum::{Json, Router};
use pacal_core::signals::CallSpec;
use serde::Deserialize;
use state::{msg, now_us, Shared, State};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};

const INDEX_HTML: &str = include_str!("../../web/index.html");
const APP_JS: &str = include_str!("../../web/app.js");
const STYLE_CSS: &str = include_str!("../../web/style.css");
const ICON_SVG: &str = include_str!("../../web/icon.svg");
const RETURNS_JS: &str = include_str!("../../web/returns.js");
const DATASET_JS: &str = include_str!("../../web/dataset.js");

#[derive(Clone)]
struct App {
    st: Shared,
    auth: Arc<Auth>,
    origin: String,
    oidc: Option<Oidc>,
    pkce: Arc<Mutex<HashMap<String, (String, u64)>>>,
    probes: returns::Probes,
    datasets: dataset::Datasets,
}

fn env(k: &str) -> Option<String> {
    std::env::var(k).ok().filter(|v| !v.trim().is_empty())
}

// Several workers even on the 1-vCPU app VM: one slow request must not stall the rest.
#[tokio::main(flavor = "multi_thread", worker_threads = 4)]
async fn main() {
    let data_dir = PathBuf::from(env("PACAL_DATA_DIR").or_else(|| env("APP_DATA_DIR")).unwrap_or_else(|| "./data".into()));
    let bind = env("PACAL_BIND").unwrap_or_else(|| "0.0.0.0:8000".into());
    let origin = env("PACAL_PUBLIC_ORIGIN").unwrap_or_else(|| "https://phasedarray-cal.east.colewinstanley.com".into());
    let dev = env("PACAL_DEV_NO_AUTH").as_deref() == Some("1");
    if dev && !bind.starts_with("127.0.0.1:") {
        eprintln!("PACAL_DEV_NO_AUTH=1 is only allowed with PACAL_BIND=127.0.0.1:<port>");
        std::process::exit(2);
    }
    let mut allowed: Vec<String> = env("PACAL_ALLOWED_USERS").map(|s| s.split(',').map(|x| x.trim().to_string()).filter(|x| !x.is_empty()).collect()).unwrap_or_default();
    if let Some(f) = env("PACAL_ALLOWED_USERS_FILE") {
        if let Ok(s) = std::fs::read_to_string(&f) {
            allowed.extend(s.lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty() && !l.starts_with('#')));
        }
    }
    // `pacal-server token-add <label>`: create a device token from a shell
    // (prints it once to stdout; only its hash is stored).
    let argv: Vec<String> = std::env::args().collect();
    if argv.get(1).map(String::as_str) == Some("token-add") {
        let a = Auth::load(&data_dir, false, vec![]).expect("data dir");
        let (t, plain) = a.create_token(argv.get(2).map(String::as_str).unwrap_or("cli"));
        eprintln!("created device token {} ({}) in {}", t.id, t.label, data_dir.display());
        println!("{plain}");
        return;
    }
    if argv.get(1).map(String::as_str) == Some("access-key-add") {
        let a = Auth::load(&data_dir, false, vec![]).expect("data dir");
        let (t, plain) = a.create_access_key(argv.get(2).map(String::as_str).unwrap_or("phone"));
        eprintln!("created web-app access key {} ({}) in {}; enter it on the sign-in page", t.id, t.label, data_dir.display());
        println!("{plain}");
        return;
    }
    if argv.get(1).map(String::as_str) == Some("token-revoke") {
        let a = Auth::load(&data_dir, false, vec![]).expect("data dir");
        let ok = a.revoke_token(argv.get(2).map(String::as_str).unwrap_or(""));
        eprintln!("{}", if ok { "revoked" } else { "no such token" });
        return;
    }
    if argv.get(1).map(String::as_str) == Some("token-list") {
        let a = Auth::load(&data_dir, false, vec![]).expect("data dir");
        for t in a.list_tokens() {
            println!("{}\t{}\t{}\tcreated {}\tlast used {}", t.id, t.kind, t.label, state::format_utc(t.created_s), if t.last_used_s > 0 { state::format_utc(t.last_used_s) } else { "never".into() });
        }
        return;
    }
    let auth = Arc::new(Auth::load(&data_dir, dev, allowed.clone()).expect("data dir writable"));
    let oidc = env("PACAL_OIDC_CLIENT_ID").map(|client_id| {
        let issuer = env("PACAL_OIDC_ISSUER").unwrap_or_else(|| "https://login.east.colewinstanley.com".into());
        let host = origin.trim_start_matches("https://").trim_start_matches("http://").trim_end_matches('/').to_string();
        Oidc { issuer, client_id, redirect_uri: format!("{origin}/auth/callback/"), audience: host }
    });
    if oidc.is_some() && allowed.is_empty() {
        eprintln!("warning: OIDC configured but no allowed users: OIDC sign-in will refuse everyone");
    }
    let (st, _rx) = State::new(data_dir.clone());
    let st: Shared = Arc::new(Mutex::new(st));
    let (probes, datasets) = spawn_loops(&st);
    let app = App { st, auth, origin, oidc, pkce: Arc::new(Mutex::new(HashMap::new())), probes, datasets };
    let router = router(app);
    eprintln!("pacal-server listening on {bind}, data in {}, dev_no_auth={dev}", data_dir.display());
    // TCP_NODELAY on every accepted socket: device acks/commands and the 20 Hz
    // level pushes are small frames that Nagle would otherwise hold for an ACK.
    use axum::serve::ListenerExt;
    let listener = tokio::net::TcpListener::bind(&bind).await.expect("bind").tap_io(|tcp| {
        if let Err(e) = tcp.set_nodelay(true) {
            eprintln!("warning: TCP_NODELAY not set: {e}");
        }
    });
    axum::serve(listener, router).await.expect("serve");
}

/// The background loops: call processing, Returns probes, level meters, dataset captures.
fn spawn_loops(st: &Shared) -> (returns::Probes, dataset::Datasets) {
    tokio::spawn(state::processing_loop(st.clone()));
    tokio::spawn(state::levels_loop(st.clone()));
    let probes = returns::new_store();
    tokio::spawn(returns::probe_loop(st.clone(), probes.clone()));
    let datasets = dataset::new_hub();
    tokio::spawn(dataset::dataset_loop(st.clone(), datasets.clone()));
    (probes, datasets)
}

fn router(app: App) -> Router {
    Router::new()
        .route("/", get(|| async { Html(INDEX_HTML) }))
        .route("/app.js", get(|| async { ([(header::CONTENT_TYPE, "text/javascript; charset=utf-8"), (header::CACHE_CONTROL, "no-cache")], APP_JS) }))
        .route("/style.css", get(|| async { ([(header::CONTENT_TYPE, "text/css; charset=utf-8"), (header::CACHE_CONTROL, "no-cache")], STYLE_CSS) }))
        .route("/icon.svg", get(|| async { ([(header::CONTENT_TYPE, "image/svg+xml")], ICON_SVG) }))
        .route("/returns.js", get(|| async { ([(header::CONTENT_TYPE, "text/javascript; charset=utf-8"), (header::CACHE_CONTROL, "no-cache")], RETURNS_JS) }))
        .route("/dataset.js", get(|| async { ([(header::CONTENT_TYPE, "text/javascript; charset=utf-8"), (header::CACHE_CONTROL, "no-cache")], DATASET_JS) }))
        .route("/api/datasets/{name}/archive.tar", get(dataset_archive))
        .route("/healthz", get(|| async { "ok" }))
        .route("/firmware/{file}", get(firmware_file))
        .route("/api/ingest", post(ingest).layer(DefaultBodyLimit::max(16 << 20)))
        .route("/api/ingest/ws", get(ingest_ws_upgrade))
        .route("/api/ingest/events", post(device_events).get(device_event_log))
        .route("/api/ingest/status", post(device_telemetry).layer(DefaultBodyLimit::max(diag::TELEMETRY_MAX_BYTES)))
        .route("/api/device/command", post(device_command))
        .route("/api/settings/room-temp", post(set_room_temp))
        .route("/api/me", get(me))
        .route("/api/sessions", get(sessions))
        .route("/api/sessions/{id}/{file}", get(session_file))
        .route("/api/tokens", get(list_tokens).post(create_token))
        .route("/api/tokens/{id}", delete(revoke_token))
        .route("/auth/code", post(code_login))
        .route("/auth/login", get(oidc_login))
        .route("/auth/callback/", get(oidc_callback))
        .route("/auth/logout", post(logout))
        .route("/ws", get(ws_upgrade))
        .with_state(app)
}

fn err(code: StatusCode, m: &str) -> Response {
    (code, Json(serde_json::json!({"error": m}))).into_response()
}

fn hdr<'a>(h: &'a HeaderMap, k: header::HeaderName) -> Option<&'a str> {
    h.get(k).and_then(|v| v.to_str().ok())
}

fn same_origin(app: &App, h: &HeaderMap) -> bool {
    app.auth.dev_no_auth || hdr(h, header::ORIGIN) == Some(app.origin.as_str())
}

fn user(app: &App, h: &HeaderMap) -> Option<auth::User> {
    app.auth.user_from_cookie(hdr(h, header::COOKIE))
}

// ---------------------------------------------------------------- device

/// Prebuilt firmware images (no secrets in them), from PACAL_FIRMWARE_DIR.
async fn firmware_file(Path(file): Path<String>) -> Response {
    const FILES: [&str; 6] = ["pacal-firmware-merged.bin", "pacal-firmware.bin", "bootloader.bin", "partitions.bin", "pacal-firmware.elf", "SHA256SUMS"];
    let Some(dir) = env("PACAL_FIRMWARE_DIR") else { return err(StatusCode::NOT_FOUND, "no firmware images on this server") };
    if !FILES.contains(&file.as_str()) {
        return err(StatusCode::NOT_FOUND, "no such file");
    }
    match tokio::task::spawn_blocking(move || std::fs::read(std::path::Path::new(&dir).join(&file)).map(|b| (b, file))).await {
        Ok(Ok((b, file))) => (
            [(header::CONTENT_TYPE, if file == "SHA256SUMS" { "text/plain".to_string() } else { "application/octet-stream".to_string() }), (header::CONTENT_DISPOSITION, format!("attachment; filename=\"{file}\""))],
            b,
        )
            .into_response(),
        _ => err(StatusCode::NOT_FOUND, "not found"),
    }
}

async fn ingest(AxState(app): AxState<App>, h: HeaderMap, body: Bytes) -> Response {
    let Some(label) = app.auth.device(hdr(&h, header::AUTHORIZATION)) else { return err(StatusCode::UNAUTHORIZED, "device token required") };
    let body_len = body.len();
    let parsed = tokio::task::spawn_blocking(move || {
        let mut out = Vec::new();
        let mut b: &[u8] = &body;
        let mut off = 0usize;
        while !b.is_empty() {
            match pacal_proto::packet::parse(b) {
                Ok((p, used)) => {
                    out.push((p, off, used));
                    b = &b[used..];
                    off += used;
                }
                Err(e) => {
                    // Diagnostics for device bring-up: what came before, the failing
                    // header if it decodes, and the raw bytes at the failure point.
                    let hexed: String = b.iter().take(64).map(|x| format!("{x:02x}")).collect();
                    let hdr_txt = match pacal_proto::packet::PacketHeader::parse(b) {
                        Ok(hd) => format!("{hd:?}"),
                        Err(he) => format!("header unreadable: {he}"),
                    };
                    let detail = format!(
                        "packet at byte {off}: {e} (body {} bytes, {} packet(s) parsed before it, {} bytes left; header {hdr_txt}; first bytes {hexed})",
                        body.len(),
                        out.len(),
                        b.len()
                    );
                    return Err(detail);
                }
            }
        }
        Ok((out, body))
    })
    .await;
    let (packets, body) = match parsed {
        Ok(Ok(x)) => x,
        Ok(Err(e)) => {
            eprintln!("ingest: 400 from device '{label}': {e}");
            app.st.lock().unwrap().device.diag.post_rejected(now_us(), &e);
            return err(StatusCode::BAD_REQUEST, &e);
        }
        Err(_) => return err(StatusCode::INTERNAL_SERVER_ERROR, "decode task failed"),
    };
    {
        // Rate-limited success log (at most one line per device every 30 s).
        static LAST: std::sync::Mutex<Option<(String, std::time::Instant, u64, u64)>> = std::sync::Mutex::new(None);
        let mut g = LAST.lock().unwrap();
        let now = std::time::Instant::now();
        let (posts, pk) = match g.as_ref() {
            Some((l, _, p, k)) if *l == label => (p + 1, k + packets.len() as u64),
            _ => (1, packets.len() as u64),
        };
        let due = match g.as_ref() {
            Some((l, t, _, _)) if *l == label => now.duration_since(*t).as_secs() >= 30,
            _ => true,
        };
        if due {
            let p0 = packets.first().map(|(p, _, _)| format!("epoch {} frames {} rate {} flags {:#x} codec {}", p.header.epoch, p.header.frames, p.header.sample_rate, p.header.flags, p.header.codec)).unwrap_or_default();
            eprintln!("ingest: ok from device '{label}': {posts} post(s), {pk} packet(s) since last log; this post {body_len} bytes, {} packet(s), first: {p0}", packets.len());
            *g = Some((label.clone(), now, 0, 0));
        } else {
            *g = Some((label.clone(), g.as_ref().unwrap().1, posts, pk));
        }
    }
    let with_raw: Vec<_> = packets.iter().map(|(p, off, used)| (p.clone(), &body[*off..*off + *used])).collect();
    let t0 = std::time::Instant::now();
    let mut st = app.st.lock().unwrap();
    let waited = t0.elapsed();
    let (accepted, end) = st.ingest(&label, &with_raw);
    st.device.diag.post_ok(now_us(), packets.len());
    drop(st);
    if t0.elapsed().as_millis() > 200 {
        eprintln!("ingest: slow: lock wait {} ms, total {} ms for {} packets", waited.as_millis(), t0.elapsed().as_millis(), packets.len());
    }
    Json(serde_json::json!({"ok": true, "packets": packets.len(), "accepted": accepted, "end_frame": end, "server_us": now_us() as i64})).into_response()
}

/// The device's WebSocket uplink (see ingest_ws.rs); device token as for POST.
async fn ingest_ws_upgrade(AxState(app): AxState<App>, h: HeaderMap, ws: WebSocketUpgrade) -> Response {
    let Some(label) = app.auth.device(hdr(&h, header::AUTHORIZATION)) else { return err(StatusCode::UNAUTHORIZED, "device token required") };
    let st = app.st.clone();
    let (auth, authorization) = (app.auth.clone(), hdr(&h, header::AUTHORIZATION).unwrap_or("").to_string());
    let still_valid = move || auth.device(Some(&authorization)).is_some();
    ws.max_message_size(ingest_ws::MAX_MESSAGE_BYTES).max_frame_size(ingest_ws::MAX_MESSAGE_BYTES).on_upgrade(move |socket| ingest_ws::run(st, label, still_valid, socket))
}

/// Device telemetry (see diag.rs): free-form JSON object, shown on the phone.
async fn device_telemetry(AxState(app): AxState<App>, h: HeaderMap, body: Bytes) -> Response {
    let Some(label) = app.auth.device(hdr(&h, header::AUTHORIZATION)) else { return err(StatusCode::UNAUTHORIZED, "device token required") };
    let v: serde_json::Value = match serde_json::from_slice(&body) {
        Ok(v) => v,
        Err(e) => return err(StatusCode::BAD_REQUEST, &format!("telemetry JSON: {e}")),
    };
    let mut st = app.st.lock().unwrap();
    if st.device.label.is_empty() {
        st.device.label = label;
    }
    match st.device.diag.telemetry(now_us(), v) {
        Ok(()) => {
            // A pending remote start/stop rides on the response (firmware >= 0.2.5).
            let mut body = serde_json::json!({"ok": true, "server_us": now_us() as i64});
            if let Some((id, name)) = st.device.diag.pending_command(now_us()) {
                body["cmd"] = serde_json::json!({"id": id, "name": name});
            }
            Json(body).into_response()
        }
        Err(e) => err(StatusCode::BAD_REQUEST, &e),
    }
}

#[derive(Deserialize)]
struct RoomTempBody {
    room_c: f64,
}

/// Web app: set the BMP388 self-heating offset from a room thermometer reading.
async fn set_room_temp(AxState(app): AxState<App>, h: HeaderMap, Json(b): Json<RoomTempBody>) -> Response {
    if user(&app, &h).is_none() {
        return err(StatusCode::UNAUTHORIZED, "sign in");
    }
    if !same_origin(&app, &h) {
        return err(StatusCode::FORBIDDEN, "origin");
    }
    let mut st = app.st.lock().unwrap();
    match st.set_room_temp(b.room_c) {
        Ok(s) => Json(serde_json::json!({"ok": true, "temp_offset_c": s.temp_offset_c})).into_response(),
        Err(e) => err(StatusCode::BAD_REQUEST, &e),
    }
}

#[derive(Deserialize)]
struct CommandBody {
    cmd: String,
}

/// Web app: queue a remote capture start/stop for the device (signed-in user,
/// same origin; only "start" and "stop" exist).
async fn device_command(AxState(app): AxState<App>, h: HeaderMap, Json(b): Json<CommandBody>) -> Response {
    let Some(u) = user(&app, &h) else { return err(StatusCode::UNAUTHORIZED, "sign in") };
    if !same_origin(&app, &h) {
        return err(StatusCode::FORBIDDEN, "origin");
    }
    let mut st = app.st.lock().unwrap();
    match st.device.diag.queue_command(now_us(), &b.cmd) {
        Ok(id) => {
            eprintln!("device: remote {} queued by {} (id {id})", b.cmd, u.user);
            // A device on the WebSocket uplink gets it now; POST devices with their next telemetry.
            let _ = st.device_tx.send(msg("cmd", serde_json::json!({"id": id, "name": b.cmd})));
            let s = st.device_status();
            st.broadcast(s);
            Json(serde_json::json!({"ok": true, "id": id})).into_response()
        }
        Err(e) => err(StatusCode::BAD_REQUEST, &e),
    }
}

#[derive(Deserialize)]
#[serde(tag = "t", rename_all = "snake_case")]
enum DeviceEvent {
    SessionStart { temp_c: f64, call: Option<CallSpec>, surface_mm: Option<f64>, label: Option<String> },
    Emit { id: u64, server_us: f64, call: Option<CallSpec> },
    SessionStop,
}

async fn device_events(AxState(app): AxState<App>, h: HeaderMap, Json(ev): Json<DeviceEvent>) -> Response {
    let Some(label) = app.auth.device(hdr(&h, header::AUTHORIZATION)) else { return err(StatusCode::UNAUTHORIZED, "device token required") };
    let mut st = app.st.lock().unwrap();
    let r = match ev {
        DeviceEvent::SessionStart { temp_c, call, surface_mm, label: l } => {
            st.start_session(&l.unwrap_or_else(|| format!("device {label}")), temp_c, call.unwrap_or_default(), surface_mm, "device").map(|id| serde_json::json!({"session": id}))
        }
        DeviceEvent::Emit { id, server_us, call } => st.add_emit(id, server_us, call).map(|_| serde_json::json!({})),
        DeviceEvent::SessionStop => st.stop_session().map(|_| serde_json::json!({})),
    };
    match r {
        Ok(v) => Json(serde_json::json!({"ok": true, "result": v, "server_us": now_us() as i64})).into_response(),
        Err(e) => err(StatusCode::CONFLICT, &e),
    }
}

async fn device_event_log(AxState(app): AxState<App>, h: HeaderMap, Query(q): Query<HashMap<String, String>>) -> Response {
    if app.auth.device(hdr(&h, header::AUTHORIZATION)).is_none() {
        return err(StatusCode::UNAUTHORIZED, "device token required");
    }
    let since: u64 = q.get("since").and_then(|s| s.parse().ok()).unwrap_or(0);
    let st = app.st.lock().unwrap();
    let ev: Vec<_> = st.emit_log.iter().filter(|(seq, _)| *seq > since).map(|(seq, e)| serde_json::json!({"seq": seq, "id": e.id, "server_us": e.server_us, "call": e.call})).collect();
    let active = st.session.as_ref().map(|s| s.meta.stopped_us.is_none()).unwrap_or(false);
    Json(serde_json::json!({"events": ev, "server_us": now_us() as i64, "session_active": active})).into_response()
}

// ---------------------------------------------------------------- people

async fn me(AxState(app): AxState<App>, h: HeaderMap) -> Response {
    match user(&app, &h) {
        Some(u) => Json(serde_json::json!({"user": u.user, "method": u.method})).into_response(),
        None => (StatusCode::UNAUTHORIZED, Json(serde_json::json!({"error": "sign in", "oidc": app.oidc.is_some(), "access_key": true}))).into_response(),
    }
}

#[derive(Deserialize)]
struct CodeBody {
    code: String,
}

async fn code_login(AxState(app): AxState<App>, h: HeaderMap, Json(b): Json<CodeBody>) -> Response {
    if !same_origin(&app, &h) {
        return err(StatusCode::FORBIDDEN, "origin");
    }
    let auth = app.auth.clone();
    let r = tokio::task::spawn_blocking(move || {
        // Slow down guessing.
        std::thread::sleep(std::time::Duration::from_millis(400));
        auth.check_access_key(&b.code)
    })
    .await
    .unwrap_or(Err("internal error"));
    match r {
        Ok((key_id, label)) => {
            let cookie = app.auth.new_session(&format!("key:{key_id}:{label}"), "access-key");
            eprintln!("auth: access-key sign-in ({label})");
            ([(header::SET_COOKIE, cookie)], Json(serde_json::json!({"ok": true}))).into_response()
        }
        Err(e) => err(StatusCode::UNAUTHORIZED, e),
    }
}

async fn oidc_login(AxState(app): AxState<App>) -> Response {
    let Some(o) = &app.oidc else { return err(StatusCode::NOT_FOUND, "login.east sign-in is not configured for this app") };
    let p = auth::new_pkce();
    let key = auth::random_token(16);
    {
        let mut m = app.pkce.lock().unwrap();
        let now = auth::now_s();
        m.retain(|_, v| v.1 + 600 > now);
        m.insert(key.clone(), (format!("{} {}", p.state, p.verifier), now));
    }
    let cookie = format!("{PKCE_COOKIE}={key}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=600");
    ([(header::SET_COOKIE, cookie)], Redirect::to(&o.authorize_url(&p))).into_response()
}

async fn oidc_callback(AxState(app): AxState<App>, h: HeaderMap, Query(q): Query<HashMap<String, String>>) -> Response {
    let Some(o) = app.oidc.clone() else { return err(StatusCode::NOT_FOUND, "not configured") };
    let key = hdr(&h, header::COOKIE).and_then(|c| auth::cookie_value(c, PKCE_COOKIE));
    let saved = key.and_then(|k| app.pkce.lock().unwrap().remove(&k)).map(|v| v.0);
    let (Some(saved), Some(code), Some(state)) = (saved, q.get("code").cloned(), q.get("state")) else { return err(StatusCode::BAD_REQUEST, "sign-in expired; try again") };
    let (want_state, verifier) = saved.split_once(' ').unwrap_or(("", ""));
    if !auth::ct_eq(want_state.as_bytes(), state.as_bytes()) {
        return err(StatusCode::BAD_REQUEST, "state mismatch");
    }
    let verifier = verifier.to_string();
    let sub = match tokio::task::spawn_blocking(move || o.exchange(&code, &verifier)).await {
        Ok(Ok(s)) => s,
        Ok(Err(e)) => {
            eprintln!("auth: oidc exchange failed: {e}");
            return err(StatusCode::UNAUTHORIZED, "sign-in failed");
        }
        Err(_) => return err(StatusCode::INTERNAL_SERVER_ERROR, "internal"),
    };
    if !app.auth.allowed_users.iter().any(|u| u == &sub) {
        eprintln!("auth: oidc user not allowed");
        return err(StatusCode::FORBIDDEN, "this account may not use the calibration app");
    }
    let cookie = app.auth.new_session(&sub, "login.east");
    // A same-origin navigation so the SameSite=Strict cookie is sent.
    ([(header::SET_COOKIE, cookie)], Html("<!doctype html><meta charset=utf-8><title>Signed in</title><script>location.replace('/')</script>")).into_response()
}

async fn logout(AxState(app): AxState<App>, h: HeaderMap) -> Response {
    if !same_origin(&app, &h) {
        return err(StatusCode::FORBIDDEN, "origin");
    }
    app.auth.end_session(hdr(&h, header::COOKIE));
    ([(header::SET_COOKIE, format!("{}=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0", auth::COOKIE))], Json(serde_json::json!({"ok": true}))).into_response()
}

async fn list_tokens(AxState(app): AxState<App>, h: HeaderMap) -> Response {
    if user(&app, &h).is_none() {
        return err(StatusCode::UNAUTHORIZED, "sign in");
    }
    Json(app.auth.list_tokens()).into_response()
}

#[derive(Deserialize)]
struct NewToken {
    label: String,
}

async fn create_token(AxState(app): AxState<App>, h: HeaderMap, Json(b): Json<NewToken>) -> Response {
    if user(&app, &h).is_none() {
        return err(StatusCode::UNAUTHORIZED, "sign in");
    }
    if !same_origin(&app, &h) {
        return err(StatusCode::FORBIDDEN, "origin");
    }
    let (t, plain) = app.auth.create_token(if b.label.trim().is_empty() { "device" } else { b.label.trim() });
    eprintln!("auth: created device token {} ({})", t.id, t.label);
    ([(header::CACHE_CONTROL, "no-store")], Json(serde_json::json!({"id": t.id, "label": t.label, "token": plain}))).into_response()
}

async fn revoke_token(AxState(app): AxState<App>, h: HeaderMap, Path(id): Path<String>) -> Response {
    if user(&app, &h).is_none() {
        return err(StatusCode::UNAUTHORIZED, "sign in");
    }
    if !same_origin(&app, &h) {
        return err(StatusCode::FORBIDDEN, "origin");
    }
    if app.auth.revoke_token(&id) {
        Json(serde_json::json!({"ok": true})).into_response()
    } else {
        err(StatusCode::NOT_FOUND, "no such token")
    }
}

async fn sessions(AxState(app): AxState<App>, h: HeaderMap) -> Response {
    if user(&app, &h).is_none() {
        return err(StatusCode::UNAUTHORIZED, "sign in");
    }
    let dir = app.st.lock().unwrap().data_dir.join("sessions");
    let list = tokio::task::spawn_blocking(move || {
        let mut v = Vec::new();
        if let Ok(rd) = std::fs::read_dir(&dir) {
            for e in rd.flatten() {
                let p = e.path();
                let meta: Option<serde_json::Value> = std::fs::read(p.join("meta.json")).ok().and_then(|b| serde_json::from_slice(&b).ok());
                if let Some(m) = meta {
                    v.push(serde_json::json!({"meta": m, "result": p.join("result.json").exists()}));
                }
            }
        }
        v.sort_by(|a, b| b["meta"]["created_us"].as_f64().partial_cmp(&a["meta"]["created_us"].as_f64()).unwrap_or(std::cmp::Ordering::Equal));
        v
    })
    .await
    .unwrap_or_default();
    Json(list).into_response()
}

/// Download a dataset as a tar (signed-in users only).
async fn dataset_archive(AxState(app): AxState<App>, h: HeaderMap, Path(name): Path<String>) -> Response {
    if user(&app, &h).is_none() {
        return err(StatusCode::UNAUTHORIZED, "sign in");
    }
    let dir = app.st.lock().unwrap().data_dir.clone();
    dataset::archive_response(dir, name).await
}

async fn session_file(AxState(app): AxState<App>, h: HeaderMap, Path((id, file)): Path<(String, String)>) -> Response {
    if user(&app, &h).is_none() {
        return err(StatusCode::UNAUTHORIZED, "sign in");
    }
    let ctype = match file.as_str() {
        "result.json" | "meta.json" => "application/json",
        "result.csv" => "text/csv; charset=utf-8",
        "detections.jsonl" | "events.jsonl" => "application/x-ndjson",
        "audio.pac" => "application/octet-stream",
        _ => return err(StatusCode::NOT_FOUND, "no such file"),
    };
    if !id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_') {
        return err(StatusCode::BAD_REQUEST, "bad id");
    }
    let (p, mem) = {
        let st = app.st.lock().unwrap();
        let mem = st.session.as_ref().filter(|s| s.meta.id == id).and_then(|s| s.result_files.clone()).and_then(|(j, c)| match file.as_str() {
            "result.json" => Some(j),
            "result.csv" => Some(c),
            _ => None,
        });
        (st.data_dir.join("sessions").join(&id).join(&file), mem)
    };
    if let Some(b) = mem {
        return ([(header::CONTENT_TYPE, ctype.to_string()), (header::CONTENT_DISPOSITION, format!("attachment; filename=\"pacal-{id}-{file}\""))], b).into_response();
    }
    match tokio::task::spawn_blocking(move || std::fs::read(p)).await {
        Ok(Ok(b)) => (
            [(header::CONTENT_TYPE, ctype.to_string()), (header::CONTENT_DISPOSITION, format!("attachment; filename=\"pacal-{id}-{file}\""))],
            b,
        )
            .into_response(),
        _ => err(StatusCode::NOT_FOUND, "not found"),
    }
}

// ---------------------------------------------------------------- websocket

async fn ws_upgrade(AxState(app): AxState<App>, h: HeaderMap, ws: WebSocketUpgrade) -> Response {
    if user(&app, &h).is_none() {
        return err(StatusCode::UNAUTHORIZED, "sign in");
    }
    if !same_origin(&app, &h) {
        return err(StatusCode::FORBIDDEN, "origin");
    }
    ws.on_upgrade(move |socket| ws_session(app, socket))
}

#[derive(Deserialize)]
#[serde(tag = "t", rename_all = "snake_case")]
enum ClientMsg {
    Ping { c: f64 },
    Start { temp_c: f64, call: Option<CallSpec>, surface_mm: Option<f64>, label: Option<String>, temp_source: Option<String> },
    Emit { id: u64, server_us: f64, call: Option<CallSpec> },
    Stop,
    Solve,
    Snapshot,
}

async fn ws_session(app: App, mut socket: WebSocket) {
    let (mut rx, snap, dev) = {
        let st = app.st.lock().unwrap();
        (st.tx.subscribe(), st.snapshot(), st.device_status())
    };
    if socket.send(Message::Text(snap.into())).await.is_err() || socket.send(Message::Text(dev.into())).await.is_err() {
        return;
    }
    // Returns mode and the dataset screen: replies for this client arrive on this channel.
    let (probe_tx, mut probe_rx) = tokio::sync::mpsc::unbounded_channel::<String>();
    loop {
        tokio::select! {
            m = socket.recv() => {
                let Some(Ok(m)) = m else { break };
                let Message::Text(t) = m else { continue };
                let reply = if let Some(r) = returns::ws_message(&app.probes, &app.st, &t, &probe_tx) { r } else if let Some(r) = dataset::ws_message(&app.datasets, &t, &probe_tx) { r } else { match serde_json::from_str::<ClientMsg>(&t) {
                    Ok(ClientMsg::Ping { c }) => Some(msg("pong", serde_json::json!({"c": c, "s": now_us()}))),
                    Ok(ClientMsg::Start { temp_c, call, surface_mm, label, temp_source }) => {
                        let mut st = app.st.lock().unwrap();
                        match st.start_session(label.as_deref().unwrap_or("phone"), temp_c, call.unwrap_or_default(), surface_mm, "phone") {
                            Ok(_) => {
                                st.set_session_temp_source(temp_source.as_deref().unwrap_or("manual"));
                                None
                            }
                            Err(e) => Some(msg("error", serde_json::json!({"error": e}))),
                        }
                    }
                    Ok(ClientMsg::Emit { id, server_us, call }) => {
                        let mut st = app.st.lock().unwrap();
                        st.add_emit(id, server_us, call).err().map(|e| msg("error", serde_json::json!({"error": e, "emit_id": id})))
                    }
                    Ok(ClientMsg::Stop) => {
                        let mut st = app.st.lock().unwrap();
                        let r = st.stop_session();
                        let s = st.snapshot();
                        st.broadcast(s);
                        r.err().map(|e| msg("error", serde_json::json!({"error": e})))
                    }
                    Ok(ClientMsg::Solve) => {
                        let mut st = app.st.lock().unwrap();
                        if let Some(s) = st.session.as_mut() { s.last_solve_n = 0; }
                        None
                    }
                    Ok(ClientMsg::Snapshot) => Some(app.st.lock().unwrap().snapshot()),
                    Err(e) => Some(msg("error", serde_json::json!({"error": format!("bad message: {e}")}))),
                } };
                if let Some(r) = reply {
                    if socket.send(Message::Text(r.into())).await.is_err() { break; }
                }
            }
            Some(r) = probe_rx.recv() => {
                if socket.send(Message::Text(r.into())).await.is_err() { break; }
            }
            b = rx.recv() => {
                match b {
                    Ok(s) => { if socket.send(Message::Text(s.into())).await.is_err() { break; } }
                    Err(tokio::sync::broadcast::error::RecvError::Lagged(_)) => {
                        let snap = app.st.lock().unwrap().snapshot();
                        if socket.send(Message::Text(snap.into())).await.is_err() { break; }
                    }
                    Err(_) => break,
                }
            }
        }
    }
}

#[cfg(test)]
mod tests;
