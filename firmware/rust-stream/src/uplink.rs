//! Uplink task (core 0): batches of ring slots -> HTTPS POST with the device
//! bearer token, persistent (keep-alive) connection, server certificate
//! checked against the ESP-IDF CA bundle. A batch is freed only after HTTP
//! 200; on failure the same batch is retried with backoff while capture keeps
//! filling the ring (10 s at 100 slots). A batch rejected as malformed (HTTP
//! 400/413/422: resending the same bytes cannot help) is split in halves
//! until the offending packets are found; those are dropped and counted
//! (`rejected` in STATUS) with the server's reason, so one bad packet cannot
//! wedge the ring. Error responses' bodies are printed.

use crate::ring::Ring;
use crate::{config::Config, Status};
use esp_idf_svc::hal::cpu::Core;
use esp_idf_svc::hal::task::thread::ThreadSpawnConfiguration;
use esp_idf_svc::http::client::{Configuration, EspHttpConnection};
use esp_idf_svc::http::Method;
use esp_idf_svc::sys::EspError;
use pacal_fw_logic::uplink::Isolator;
use pacal_proto::packet::PacketHeader;
use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::Duration;

/// Up to 1.6 s of audio per request.
const MAX_SLOTS: usize = 16;
const MAX_BYTES: usize = 640 * 1024;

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

/// `{base}/api/ingest/status` from the configured ingest URL.
fn status_url(ingest: &str) -> String {
    match ingest.trim_end_matches('/').strip_suffix("/api/ingest") {
        Some(base) => format!("{base}/api/ingest/status"),
        None => format!("{}/status", ingest.trim_end_matches('/')),
    }
}

/// One telemetry post (no retry: a failed one is simply dropped).
fn post_status(c: &mut EspHttpConnection, url: &str, auth: &str, body: &str) -> Result<u16, EspError> {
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
    let mut sink = [0u8; 128];
    while c.read(&mut sink)? > 0 {}
    Ok(code)
}

fn run(cfg: Config, boot_id: u32, ring: Arc<Ring>, status: Arc<Status>) {
    if cfg.token.is_empty() {
        log_warn!("uplink: no token set (set token <token>); audio will not be uploaded");
    }
    let tel_url = status_url(&cfg.url);
    let mut last_tel = 0u64;
    let mut tel_last_code = 0i32;
    let mut sent_bytes = 0u64;
    let auth = format!("Bearer {}", cfg.token);
    let mut conn: Option<EspHttpConnection> = None;
    let mut backoff_ms = 500u64;
    let mut iso = Isolator::new(MAX_SLOTS);
    loop {
        if cfg.token.is_empty() || !status.wifi_up.load(Ordering::Relaxed) {
            std::thread::sleep(Duration::from_millis(200));
            continue;
        }
        // Telemetry between audio posts: every 2 s, or soon (>= 250 ms after
        // the previous one) after an ERROR/WARN line or a capture stop.
        let now = crate::now_ms();
        let urgent = crate::telemetry::URGENT.load(Ordering::SeqCst);
        if now - last_tel >= 2000 || (urgent && now - last_tel >= 250) {
            crate::telemetry::URGENT.store(false, Ordering::SeqCst);
            last_tel = now;
            if conn.is_none() {
                conn = connect().ok();
            }
            if let Some(c) = conn.as_mut() {
                let body = crate::telemetry::body(&status, &ring, boot_id, sent_bytes);
                let code = match post_status(c, &tel_url, &auth, &body) {
                    Ok(code) => code as i32,
                    Err(_) => {
                        conn = None;
                        -1
                    }
                };
                // Plain println (not log_*): telemetry trouble must not
                // trigger more telemetry. Only changes are printed.
                if code != tel_last_code {
                    println!("PACAL telemetry: {} ({tel_url})", if code == 200 { "posting".to_string() } else if code < 0 { "connection error; dropped".to_string() } else { format!("HTTP {code}; dropped") });
                    tel_last_code = code;
                }
            }
        }
        let batch = ring.take_batch(iso.batch_limit(), MAX_BYTES);
        if batch.is_empty() {
            std::thread::sleep(Duration::from_millis(30));
            continue;
        }
        let total: usize = batch.iter().map(|b| b.1 as usize).sum();
        if conn.is_none() {
            match connect() {
                Ok(c) => conn = Some(c),
                Err(e) => {
                    log_warn!("uplink: client init failed: {e}");
                    ring.abort();
                    std::thread::sleep(Duration::from_millis(backoff_ms));
                    continue;
                }
            }
        }
        let c = conn.as_mut().unwrap();
        let len = total.to_string();
        let headers = [
            ("Authorization", auth.as_str()),
            ("Content-Type", "application/octet-stream"),
            ("Content-Length", len.as_str()),
            ("X-Pacal-Firmware", crate::telemetry::fw()),
        ];
        // Status and, for errors, the first 300 bytes of the body (the
        // server's reason, e.g. "packet at byte N: ...").
        let mut body = [0u8; 300];
        let result = (|| -> Result<(u16, usize), EspError> {
            c.initiate_request(Method::Post, &cfg.url, &headers)?;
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
        let reason = |n: usize| String::from_utf8_lossy(&body[..n]).trim().replace(['\r', '\n'], " ");
        match result {
            Ok((200, _)) => {
                ring.release();
                iso.accepted(batch.len());
                status.packets_sent.fetch_add(batch.len() as u32, Ordering::Relaxed);
                status.kbytes_sent.fetch_add((total / 1000) as u32, Ordering::Relaxed);
                sent_bytes += total as u64;
                status.token_rejected.store(false, Ordering::Relaxed);
                backoff_ms = 500;
            }
            Ok((code @ (400 | 413 | 422), n)) => {
                status.posts_failed.fetch_add(1, Ordering::Relaxed);
                if iso.rejected(batch.len()) {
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
                backoff_ms = (backoff_ms * 2).min(5000);
            }
            Err(e) => {
                ring.abort();
                conn = None;
                status.posts_failed.fetch_add(1, Ordering::Relaxed);
                log_warn!("uplink: {e}; reconnecting in {backoff_ms} ms");
                std::thread::sleep(Duration::from_millis(backoff_ms));
                backoff_ms = (backoff_ms * 2).min(5000);
            }
        }
    }
}
