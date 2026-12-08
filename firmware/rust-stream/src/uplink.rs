//! Uplink task (core 0).
//!
//! **WebSocket (0.3.0, preferred):** `wss://{host}/api/ingest/ws`, bearer
//! token on the upgrade, TLS with the CA bundle.
//! * Device to server: binary frames, one PAC1 packet each, sent as soon as
//!   the packetizer finishes it. Text frames carry the telemetry JSON (every
//!   2 s and on events).
//! * Server to device: `ack` frees ring slots up to (boot, epoch,
//!   end_frame); unacked packets are resent after a reconnect (the server
//!   de-duplicates by frame index). `cmd` runs start/stop like the telemetry
//!   response does; `reject` drops one packet and counts it.
//! * Reconnect backoff 1, 2, 4 ... 30 s. After 3 failed attempts in a row it
//!   falls back to POST and retries the WebSocket every 60 s.
//!
//! **HTTPS POST (fallback, as up to 0.2.5):** batches of ring slots -> POST
//! /api/ingest with the bearer token, keep-alive, certificate checked. A
//! batch is freed only after HTTP 200; on failure the same batch is retried
//! with backoff. A batch rejected as malformed (HTTP 400/413/422) is split in
//! halves until the offending packets are found; those are dropped and
//! counted (`rejected`), so one bad packet cannot wedge the ring. Telemetry
//! goes to /api/ingest/status, whose response may carry a command.

use crate::ring::Ring;
use crate::{config::Config, Status};
use esp_idf_svc::hal::cpu::Core;
use esp_idf_svc::hal::task::thread::ThreadSpawnConfiguration;
use esp_idf_svc::http::client::{Configuration, EspHttpConnection};
use esp_idf_svc::http::Method;
use esp_idf_svc::sys::EspError;
use crate::ws::WsClient;
use pacal_fw_logic::remote::{parse_cmd, parse_server_msg, Action, Cmd, Remote, ServerMsg, MAX_RESPONSE};
use pacal_fw_logic::uplink::Isolator;
use pacal_proto::packet::PacketHeader;
use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::Duration;

/// POST: up to 1.6 s of audio per request.
const BATCH_MS: usize = 1600;
const MAX_BYTES: usize = 640 * 1024;
/// WebSocket: failed attempts in a row before falling back to POST.
const WS_FALLBACK_AFTER: u32 = 3;
const WS_RETRY_FROM_POST_MS: u64 = 60_000;
const WS_CONNECT_TIMEOUT_MS: u64 = 12_000;

pub fn spawn(cfg: Config, boot_id: u32, ring: Arc<Ring>, status: Arc<Status>) {
    ThreadSpawnConfiguration { name: Some(c"pacal-uplink"), stack_size: 12 * 1024, priority: 10, pin_to_core: Some(Core::Core0), ..Default::default() }
        .set()
        .expect("thread config");
    std::thread::Builder::new().stack_size(12 * 1024).spawn(move || run(cfg, boot_id, ring, status)).expect("uplink thread");
    ThreadSpawnConfiguration::default().set().expect("thread config");
}

fn connect() -> Result<EspHttpConnection, EspError> {
    EspHttpConnection::new(&Configuration {
        crt_bundle_attach: Some(esp_idf_svc::sys::esp_crt_bundle_attach),
        timeout: Some(Duration::from_secs(15)),
        keep_alive_enable: true,
        buffer_size: Some(1024),
        buffer_size_tx: Some(1024),
        ..Default::default()
    })
}

/// `wss://{host}/api/ingest/ws` from the configured ingest URL
/// (`ws://` for an `http://` URL).
fn ws_url(ingest: &str) -> String {
    let base = ingest.trim_end_matches('/');
    let base = base.strip_suffix("/api/ingest").unwrap_or(base);
    let base = if let Some(rest) = base.strip_prefix("https://") {
        format!("wss://{rest}")
    } else if let Some(rest) = base.strip_prefix("http://") {
        format!("ws://{rest}")
    } else {
        base.to_string()
    };
    format!("{base}/api/ingest/ws")
}

/// `{base}/api/ingest/status` from the configured ingest URL.
fn status_url(ingest: &str) -> String {
    match ingest.trim_end_matches('/').strip_suffix("/api/ingest") {
        Some(base) => format!("{base}/api/ingest/status"),
        None => format!("{}/status", ingest.trim_end_matches('/')),
    }
}

/// One telemetry post (no retry: a failed one is simply dropped). Returns
/// the status and the response body if it fits MAX_RESPONSE (else None).
fn post_status(c: &mut EspHttpConnection, url: &str, auth: &str, body: &str) -> Result<(u16, Option<Vec<u8>>), EspError> {
    let len = body.len().to_string();
    let headers = [
        ("Authorization", auth),
        ("Content-Type", "application/json"),
        ("Content-Length", len.as_str()),
        ("X-Pacal-Firmware", crate::telemetry::fw()),
    ];
    c.initiate_request(Method::Post, url, &headers)?;
    c.write_all(body.as_bytes())?;
    c.initiate_response()?;
    let code = c.status();
    let mut resp = Vec::with_capacity(128);
    let mut sink = [0u8; 128];
    let mut fits = true;
    loop {
        let n = c.read(&mut sink)?;
        if n == 0 {
            break;
        }
        if fits && resp.len() + n <= MAX_RESPONSE {
            resp.extend_from_slice(&sink[..n]);
        } else {
            fits = false;
        }
    }
    Ok((code, fits.then_some(resp)))
}

struct Uplink {
    cfg: Config,
    boot_id: u32,
    ring: Arc<Ring>,
    status: Arc<Status>,
    auth: String,
    tel_url: String,
    last_tel: u64,
    tel_last_code: i32,
    sent_bytes: u64,
    conn: Option<EspHttpConnection>,
    backoff_ms: u64,
    iso: Isolator,
    // Remote start/stop (RAM only: after a reboot a still-pending command
    // runs once). Only over TLS (certificate checked by the CA bundle).
    remote: Remote,
    remote_ok: bool,
}

impl Uplink {
    fn telemetry_due(&self) -> bool {
        let now = crate::now_ms();
        let urgent = crate::telemetry::URGENT.load(Ordering::SeqCst);
        now - self.last_tel >= 2000 || (urgent && now - self.last_tel >= 250)
    }

    fn telemetry_body(&mut self) -> String {
        crate::telemetry::URGENT.store(false, Ordering::SeqCst);
        self.last_tel = crate::now_ms();
        crate::telemetry::body(&self.status, &self.ring, self.boot_id, self.sent_bytes, &self.remote)
    }

    fn run_cmd(&mut self, cmd: &Cmd) {
        if !self.remote_ok {
            return;
        }
        if let Some(action) = self.remote.accept(cmd) {
            log_info!("remote {} (id {}) from server", cmd.name, cmd.id);
            match action {
                Action::Start => crate::request_start(&self.status),
                Action::Stop => crate::request_stop(&self.status),
                Action::Unknown => println!("PACAL remote command not run: unknown"),
            }
            // Ack and new run state to the UI soon (>= 250 ms).
            crate::telemetry::URGENT.store(true, Ordering::SeqCst);
        }
    }

    fn count_sent(&mut self, packets: usize, bytes: usize) {
        self.status.packets_sent.fetch_add(packets as u32, Ordering::Relaxed);
        self.sent_bytes += bytes as u64;
        self.status.kbytes_sent.store((self.sent_bytes / 1000) as u32, Ordering::Relaxed);
    }

    /// Open a WebSocket and wait until it is connected (or failed).
    fn ws_connect(&mut self, url: &str) -> Result<WsClient, String> {
        let client = WsClient::start(url, &self.cfg.token)?;
        let t0 = crate::now_ms();
        loop {
            if client.is_connected() {
                // Nagle off on this connection (each connection is a new
                // client and socket, so this runs after every reconnect).
                match crate::sock::set_nodelay(client.socket()) {
                    Ok(()) => log_info!("uplink: TCP_NODELAY on (WebSocket, fd {})", client.socket()),
                    Err(e) => log_warn!("uplink: TCP_NODELAY not set on the WebSocket: {e}"),
                }
                return Ok(client);
            }
            if client.shared().lost.load(Ordering::SeqCst) {
                return Err("connection refused or upgrade failed".into());
            }
            if crate::now_ms() - t0 > WS_CONNECT_TIMEOUT_MS {
                return Err("connect timeout".into());
            }
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    /// Stream until the connection is lost.
    fn ws_session(&mut self, client: WsClient) -> String {
        // Everything unacked goes again; the server de-duplicates.
        self.ring.rewind();
        self.conn = None; // no POST connection (TLS memory) while streaming
        self.status.uplink_ws.store(true, Ordering::SeqCst);
        crate::telemetry::URGENT.store(true, Ordering::SeqCst);
        let mut last_ping = crate::now_ms();
        let reason = loop {
            if client.shared().lost.load(Ordering::SeqCst) || !client.is_connected() {
                break "connection lost".to_string();
            }
            if self.cfg.token.is_empty() || !self.status.wifi_up.load(Ordering::Relaxed) {
                break "Wi-Fi down".to_string();
            }
            // Server messages.
            while let Some(text) = client.shared().pop_text() {
                match parse_server_msg(&text) {
                    Some(ServerMsg::Ack { boot_id, epoch, end_frame }) if boot_id == self.boot_id => {
                        self.ring.ack(epoch, end_frame);
                    }
                    Some(ServerMsg::Cmd(cmd)) => self.run_cmd(&cmd),
                    Some(ServerMsg::Reject { boot_id, epoch, first_frame, reason }) if boot_id == self.boot_id => {
                        if self.ring.reject(epoch, first_frame) {
                            self.status.packets_rejected.fetch_add(1, Ordering::Relaxed);
                            log_error!("uplink: server rejected packet epoch {epoch} first_frame {first_frame}; dropped it: {reason}");
                        }
                    }
                    _ => {}
                }
            }
            self.status.ws_rtt_ms.store(client.shared().rtt_ms.load(Ordering::Relaxed), Ordering::Relaxed);
            // Telemetry text frame.
            if self.telemetry_due() {
                let body = self.telemetry_body();
                if !client.send_text(&body, 5000) {
                    break "telemetry send failed".to_string();
                }
            }
            // RTT ping (the client's own keep-alive pings run every 10 s too).
            if crate::now_ms() - last_ping >= 10_000 {
                last_ping = crate::now_ms();
                client.send_rtt_ping();
            }
            // Packets, oldest unsent first, as soon as they are queued.
            let mut sent = 0;
            let mut failed = false;
            while sent < 16 {
                let Some((slot, len)) = self.ring.next_unsent() else { break };
                if client.send_bin(self.ring.slot(slot, len), 5000) {
                    self.ring.mark_sent();
                    self.count_sent(1, len as usize);
                    sent += 1;
                } else {
                    failed = true;
                    break;
                }
            }
            if failed {
                break "send failed".to_string();
            }
            if sent == 0 {
                std::thread::sleep(Duration::from_millis(5));
            }
        };
        self.status.uplink_ws.store(false, Ordering::SeqCst);
        drop(client);
        reason
    }

    /// HTTPS POST: esp_http_client keeps its socket private, so set
    /// TCP_NODELAY on any TCP socket that lacks it once a request has opened
    /// the connection (the uplink's are the only TCP sockets).
    fn post_nodelay(&self) {
        for fd in crate::sock::nodelay_all_tcp() {
            log_info!("uplink: TCP_NODELAY on (HTTPS POST, fd {fd})");
        }
    }

    /// One iteration of the HTTPS POST uplink (telemetry when due, then one
    /// batch).
    fn post_iteration(&mut self) {
        let status = self.status.clone();
        let ring = self.ring.clone();
        // Telemetry between audio posts: every 2 s, or soon (>= 250 ms after
        // the previous one) after an ERROR/WARN line or a capture stop.
        if self.telemetry_due() {
            if self.conn.is_none() {
                self.conn = connect().ok();
            }
            if self.conn.is_some() {
                let body = self.telemetry_body();
                let res = post_status(self.conn.as_mut().unwrap(), &self.tel_url, &self.auth, &body);
                let code = match res {
                    Ok((code, resp)) => {
                        if code == 200 {
                            if let Some(cmd) = resp.as_deref().and_then(parse_cmd) {
                                self.run_cmd(&cmd);
                            }
                        }
                        code as i32
                    }
                    Err(_) => {
                        self.conn = None;
                        -1
                    }
                };
                if code >= 0 {
                    self.post_nodelay();
                }
                // Plain println (not log_*): telemetry trouble must not
                // trigger more telemetry. Only changes are printed.
                if code != self.tel_last_code {
                    let tel_url = &self.tel_url;
                    println!("PACAL telemetry: {} ({tel_url})", if code == 200 { "posting".to_string() } else if code < 0 { "connection error; dropped".to_string() } else { format!("HTTP {code}; dropped") });
                    self.tel_last_code = code;
                }
            }
        }
        let batch = ring.take_batch(self.iso.batch_limit(), MAX_BYTES);
        if batch.is_empty() {
            std::thread::sleep(Duration::from_millis(30));
            return;
        }
        let total: usize = batch.iter().map(|b| b.1 as usize).sum();
        if self.conn.is_none() {
            match connect() {
                Ok(c) => self.conn = Some(c),
                Err(e) => {
                    log_warn!("uplink: client init failed: {e}");
                    ring.abort();
                    std::thread::sleep(Duration::from_millis(self.backoff_ms));
                    return;
                }
            }
        }
        let backoff_ms = self.backoff_ms;
        let c = self.conn.as_mut().unwrap();
        let len = total.to_string();
        let headers = [
            ("Authorization", self.auth.as_str()),
            ("Content-Type", "application/octet-stream"),
            ("Content-Length", len.as_str()),
            ("X-Pacal-Firmware", crate::telemetry::fw()),
        ];
        // Status and, for errors, the first 300 bytes of the body (the
        // server's reason, e.g. "packet at byte N: ...").
        let mut body = [0u8; 300];
        let url = self.cfg.url.clone();
        let result = (|| -> Result<(u16, usize), EspError> {
            c.initiate_request(Method::Post, &url, &headers)?;
            for &(slot, l) in &batch {
                c.write_all(ring.slot(slot, l))?;
            }
            c.initiate_response()?;
            let code = c.status();
            let mut n = 0;
            let mut sink = [0u8; 256];
            loop {
                let got = if code != 200 && n < body.len() { c.read(&mut body[n..])? } else { c.read(&mut sink)? };
                if got == 0 {
                    break;
                }
                if code != 200 && n < body.len() {
                    n += got;
                }
            }
            Ok((code, n))
        })();
        status.last_http_status.store(result.as_ref().map(|c| c.0 as i32).unwrap_or(-1), Ordering::Relaxed);
        if result.is_ok() {
            self.post_nodelay();
        }
        let reason = |n: usize| String::from_utf8_lossy(&body[..n]).trim().replace(['\r', '\n'], " ");
        match result {
            Ok((200, _)) => {
                ring.release();
                self.iso.accepted(batch.len());
                self.count_sent(batch.len(), total);
                status.token_rejected.store(false, Ordering::Relaxed);
                self.backoff_ms = 500;
            }
            Ok((code @ (400 | 413 | 422), n)) => {
                status.posts_failed.fetch_add(1, Ordering::Relaxed);
                if self.iso.rejected(batch.len()) {
                    let (slot, l) = batch[0];
                    let what = match PacketHeader::parse(ring.slot(slot, l)) {
                        Ok(h) => format!("epoch {} first_frame {} frames {} codec {} {} bytes", h.epoch, h.first_frame, h.frames, h.codec, l),
                        Err(e) => format!("{l} bytes, header unreadable: {e}"),
                    };
                    ring.release();
                    status.packets_rejected.fetch_add(1, Ordering::Relaxed);
                    log_error!("uplink: HTTP {code}: server rejected one packet ({what}); dropped it: {}", reason(n));
                } else {
                    ring.abort();
                    log_warn!("uplink: HTTP {code} for a batch of {} packets: {}; resending in halves to find the bad packet", batch.len(), reason(n));
                }
            }
            Ok((401 | 403, n)) => {
                ring.abort();
                if !status.token_rejected.swap(true, Ordering::Relaxed) {
                    log_error!("uplink: server rejected the token (HTTP 401/403: {}); create a new one in the web app and set token", reason(n));
                }
                std::thread::sleep(Duration::from_secs(10));
            }
            Ok((code, n)) => {
                ring.abort();
                status.posts_failed.fetch_add(1, Ordering::Relaxed);
                log_warn!("uplink: HTTP {code}: {}; retrying in {backoff_ms} ms", reason(n));
                std::thread::sleep(Duration::from_millis(backoff_ms));
                self.backoff_ms = (backoff_ms * 2).min(5000);
            }
            Err(e) => {
                ring.abort();
                self.conn = None;
                status.posts_failed.fetch_add(1, Ordering::Relaxed);
                log_warn!("uplink: {e}; reconnecting in {backoff_ms} ms");
                std::thread::sleep(Duration::from_millis(backoff_ms));
                self.backoff_ms = (backoff_ms * 2).min(5000);
            }
        }
    }
}

fn run(cfg: Config, boot_id: u32, ring: Arc<Ring>, status: Arc<Status>) {
    if cfg.token.is_empty() {
        log_warn!("uplink: no token set (set token <token>); audio will not be uploaded");
    }
    let pkt_ms = status.pkt_ms.load(Ordering::Relaxed).max(1) as usize;
    let max_slots = (BATCH_MS / pkt_ms).max(1);
    let ws = ws_url(&cfg.url);
    let mut u = Uplink {
        auth: format!("Bearer {}", cfg.token),
        tel_url: status_url(&cfg.url),
        remote_ok: cfg.url.starts_with("https://"),
        boot_id,
        ring,
        status,
        last_tel: 0,
        tel_last_code: 0,
        sent_bytes: 0,
        conn: None,
        backoff_ms: 500,
        iso: Isolator::new(max_slots),
        remote: Remote::default(),
        cfg,
    };
    // Transport state: WebSocket first; POST after WS_FALLBACK_AFTER failed
    // attempts in a row, with a WebSocket retry every minute.
    let mut use_ws = true;
    let mut fails = 0u32;
    let mut next_ws_try = 0u64;
    loop {
        if u.cfg.token.is_empty() || !u.status.wifi_up.load(Ordering::Relaxed) {
            std::thread::sleep(Duration::from_millis(200));
            continue;
        }
        if use_ws || crate::now_ms() >= next_ws_try {
            match u.ws_connect(&ws) {
                Ok(client) => {
                    u.status.ws_connects.fetch_add(1, Ordering::Relaxed);
                    log_info!("uplink: WebSocket connected ({ws}){}", if use_ws { "" } else { "; leaving the POST fallback" });
                    use_ws = true;
                    fails = 0;
                    let why = u.ws_session(client);
                    log_warn!("uplink: WebSocket {why}; reconnecting");
                    std::thread::sleep(Duration::from_secs(1));
                }
                Err(e) => {
                    u.status.ws_failures.fetch_add(1, Ordering::Relaxed);
                    fails += 1;
                    if use_ws && fails >= WS_FALLBACK_AFTER {
                        use_ws = false;
                        next_ws_try = crate::now_ms() + WS_RETRY_FROM_POST_MS;
                        log_warn!("uplink: WebSocket failed {fails} times ({e}); using HTTPS POST, WebSocket retry every 60 s");
                    } else if use_ws {
                        let backoff = (1u64 << (fails - 1).min(5)).min(30);
                        log_warn!("uplink: WebSocket attempt {fails} failed ({e}); retrying in {backoff} s");
                        std::thread::sleep(Duration::from_secs(backoff));
                    } else {
                        next_ws_try = crate::now_ms() + WS_RETRY_FROM_POST_MS;
                    }
                }
            }
            continue;
        }
        u.post_iteration();
    }
}
