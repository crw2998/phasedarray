//! Uplink task (core 0): batches of ring slots -> HTTPS POST with the device
//! bearer token, persistent (keep-alive) connection, server certificate
//! checked against the ESP-IDF CA bundle. A batch is freed only after HTTP
//! 200; on failure the same batch is retried with backoff while capture keeps
//! filling the ring (10 s at 100 slots).

use crate::ring::Ring;
use crate::{config::Config, Status};
use esp_idf_svc::hal::cpu::Core;
use esp_idf_svc::hal::task::thread::ThreadSpawnConfiguration;
use esp_idf_svc::http::client::{Configuration, EspHttpConnection};
use esp_idf_svc::http::Method;
use esp_idf_svc::sys::EspError;
use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::Duration;

/// Up to 1.6 s of audio per request.
const MAX_SLOTS: usize = 16;
const MAX_BYTES: usize = 640 * 1024;

pub fn spawn(cfg: Config, ring: Arc<Ring>, status: Arc<Status>) {
    ThreadSpawnConfiguration { name: Some(c"pacal-uplink"), stack_size: 12 * 1024, priority: 10, pin_to_core: Some(Core::Core0), ..Default::default() }
        .set()
        .expect("thread config");
    std::thread::Builder::new().stack_size(12 * 1024).spawn(move || run(cfg, ring, status)).expect("uplink thread");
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

fn run(cfg: Config, ring: Arc<Ring>, status: Arc<Status>) {
    if cfg.token.is_empty() {
        println!("PACAL uplink: no token set (set token <token>); audio will not be uploaded");
    }
    let auth = format!("Bearer {}", cfg.token);
    let mut conn: Option<EspHttpConnection> = None;
    let mut backoff_ms = 500u64;
    loop {
        if cfg.token.is_empty() || !status.wifi_up.load(Ordering::Relaxed) {
            std::thread::sleep(Duration::from_millis(200));
            continue;
        }
        let batch = ring.take_batch(MAX_SLOTS, MAX_BYTES);
        if batch.is_empty() {
            std::thread::sleep(Duration::from_millis(30));
            continue;
        }
        let total: usize = batch.iter().map(|b| b.1 as usize).sum();
        if conn.is_none() {
            match connect() {
                Ok(c) => conn = Some(c),
                Err(e) => {
                    println!("PACAL uplink: client init failed: {e}");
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
            ("X-Pacal-Firmware", env!("CARGO_PKG_VERSION")),
        ];
        let result = (|| -> Result<u16, EspError> {
            c.initiate_request(Method::Post, &cfg.url, &headers)?;
            for &(slot, l) in &batch {
                c.write_all(ring.slot(slot, l))?;
            }
            c.initiate_response()?;
            let code = c.status();
            let mut sink = [0u8; 256];
            while c.read(&mut sink)? > 0 {}
            Ok(code)
        })();
        status.last_http_status.store(result.as_ref().map(|c| *c as i32).unwrap_or(-1), Ordering::Relaxed);
        match result {
            Ok(200) => {
                ring.release();
                status.packets_sent.fetch_add(batch.len() as u32, Ordering::Relaxed);
                status.kbytes_sent.fetch_add((total / 1000) as u32, Ordering::Relaxed);
                status.token_rejected.store(false, Ordering::Relaxed);
                backoff_ms = 500;
            }
            Ok(401) | Ok(403) => {
                ring.abort();
                if !status.token_rejected.swap(true, Ordering::Relaxed) {
                    println!("PACAL uplink: server rejected the token (HTTP 401/403); create a new one in the web app and set token");
                }
                std::thread::sleep(Duration::from_secs(10));
            }
            Ok(code) => {
                ring.abort();
                status.posts_failed.fetch_add(1, Ordering::Relaxed);
                println!("PACAL uplink: HTTP {code}; retrying in {backoff_ms} ms");
                std::thread::sleep(Duration::from_millis(backoff_ms));
                backoff_ms = (backoff_ms * 2).min(5000);
            }
            Err(e) => {
                ring.abort();
                conn = None;
                status.posts_failed.fetch_add(1, Ordering::Relaxed);
                println!("PACAL uplink: {e}; reconnecting in {backoff_ms} ms");
                std::thread::sleep(Duration::from_millis(backoff_ms));
                backoff_ms = (backoff_ms * 2).min(5000);
            }
        }
    }
}
