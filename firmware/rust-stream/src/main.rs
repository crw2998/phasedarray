//! Controller E7 calibration streaming firmware.
//!
//! Captures all eight PDM microphone slots with the validated C component
//! (`firmware/native_pdm.c`, linked as an ESP-IDF component via FFI), halves
//! the rate to 24 kHz with the shared halfband filter, packs 100 ms packets
//! (lossless Rice coding, frame counter, esp_timer + SNTP stamps, gap and
//! overflow markers) into a PSRAM ring, and uploads them over HTTPS to the
//! calibration server. Wi-Fi credentials and the upload token live in NVS,
//! set over the USB serial console; nothing secret is compiled in.
//!
//! Tasks
//! * main: console, BOOT button, USB-supply (CC) re-checks, status.
//! * capture (core 1, high priority): native_pdm_read -> packetizer -> ring.
//! * uplink (core 0): ring -> HTTPS POST /api/ingest, keep-alive, retry.
//! * net (core 0): Wi-Fi station + SNTP.

mod capture;
mod config;
mod net;
mod power;
mod ring;
mod uplink;

use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::peripherals::Peripherals;
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use pacal_fw_logic::console::{self, Command, Key, LineBuffer, Value};
use std::sync::atomic::{AtomicBool, AtomicI32, AtomicU32, Ordering};
use std::sync::Arc;
use std::time::Duration;

/// Shared status between tasks (all lock-free).
#[derive(Default)]
pub struct Status {
    /// Streaming requested (console, BOOT, autostart); capture follows it.
    pub run: AtomicBool,
    /// Capture is actually running (mic power on, DMA active).
    pub capturing: AtomicBool,
    pub wifi_up: AtomicBool,
    pub sntp_synced: AtomicBool,
    // 32-bit counters: the Xtensa LX7 has no 64-bit atomics.
    pub packets_queued: AtomicU32,
    pub packets_sent: AtomicU32,
    pub kbytes_sent: AtomicU32,
    pub posts_failed: AtomicU32,
    pub last_http_status: AtomicI32,
    pub dropped_frames: AtomicU32,
    pub dma_overflows: AtomicU32,
    pub epoch: AtomicU32,
    pub ring_fill: AtomicU32,
    pub token_rejected: AtomicBool,
}

fn main() {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();
    // Safe outputs first: mic power off, clocks disabled.
    power::safe_init();

    let peripherals = Peripherals::take().expect("peripherals");
    let sysloop = EspSystemEventLoop::take().expect("event loop");
    let nvs_part = EspDefaultNvsPartition::take().expect("nvs partition");
    let store = config::Store::new(nvs_part.clone()).expect("nvs namespace");
    let cfg = store.load();
    let adc = power::Adc::new();

    let boot_id = unsafe { esp_idf_svc::sys::esp_random() };
    println!("\nPACAL READY firmware {} boot_id {boot_id:08x}; mic power and clocks off", env!("CARGO_PKG_VERSION"));
    println!("PACAL PSRAM {} bytes; {}", unsafe { esp_idf_svc::sys::esp_psram_get_size() }, if adc.calibrated() { "CC ADC calibrated" } else { "CC ADC NOT calibrated: capture will be refused" });
    config::print(&cfg);
    if cfg.token.is_empty() || cfg.ssid.is_empty() {
        println!("PACAL NOTE provision with: set ssid <name> / set pass <password> / set token <token> / reboot (type help)");
    }

    let status = Arc::new(Status::default());
    let ring = Arc::new(ring::Ring::new());
    println!("PACAL ring {} slots x {} bytes in {}", ring.nslots(), ring::SLOT_BYTES, if ring.in_psram() { "PSRAM" } else { "internal RAM (PSRAM missing!)" });

    net::spawn(peripherals.modem, sysloop, nvs_part, cfg.clone(), status.clone());
    uplink::spawn(cfg.clone(), ring.clone(), status.clone());
    capture::spawn(cfg.clone(), boot_id, ring.clone(), status.clone(), adc.clone());

    if cfg.autostart {
        println!("PACAL autostart: streaming requested");
        status.run.store(true, Ordering::SeqCst);
    }

    // Main loop: console, BOOT button, periodic supply check and status.
    let mut lines = LineBuffer::default();
    let mut boot_pressed_at: Option<u64> = None;
    let mut ignore_boot_until_release = false;
    let mut last_cc_check = now_ms();
    let mut last_status = now_ms();
    let mut buf = [0u8; 64];
    loop {
        // Non-blocking console read (USB Serial/JTAG VFS without driver), as in bringup/capture.
        let n = unsafe { esp_idf_svc::sys::read(0, buf.as_mut_ptr() as *mut _, buf.len()) };
        if n > 0 {
            for l in lines.feed(&buf[..n as usize]) {
                match l {
                    Ok(line) => handle(&line, &store, &status),
                    Err(e) => println!("PACAL ERROR {e}"),
                }
            }
        }
        // BOOT: a 0.15..1.5 s press toggles streaming.
        let now = now_ms();
        let pressed = power::boot_pressed();
        if ignore_boot_until_release {
            if !pressed {
                ignore_boot_until_release = false;
            }
        } else if pressed {
            boot_pressed_at.get_or_insert(now);
        } else if let Some(t) = boot_pressed_at.take() {
            let held = now - t;
            if (150..=1500).contains(&held) {
                let run = !status.run.load(Ordering::SeqCst);
                println!("PACAL BOOT: streaming {}", if run { "requested" } else { "stopping" });
                status.run.store(run, Ordering::SeqCst);
                ignore_boot_until_release = true;
            }
        }
        // While capturing, re-check the USB supply every 5 s (the same CC
        // bench window the power test and capture bring-up use).
        if status.capturing.load(Ordering::SeqCst) && now - last_cc_check > 5000 {
            last_cc_check = now;
            match adc.cc_window_ok(16) {
                Ok(true) => {}
                Ok(false) | Err(_) => {
                    println!("PACAL ERROR USB CC outside the bench window while capturing: stopping (mic power off)");
                    status.run.store(false, Ordering::SeqCst);
                }
            }
        }
        if now - last_status > 10_000 {
            last_status = now;
            if status.run.load(Ordering::SeqCst) || status.packets_queued.load(Ordering::Relaxed) > 0 {
                print_status(&status, &ring);
            }
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

pub fn now_ms() -> u64 {
    (unsafe { esp_idf_svc::sys::esp_timer_get_time() } / 1000) as u64
}

fn print_status(s: &Status, ring: &ring::Ring) {
    println!(
        "PACAL STATUS run={} capturing={} wifi={} sntp={} epoch={} queued={} sent={} ({} kB) ring={}/{} dropped_frames={} dma_overflows={} http={} failed_posts={}{}",
        s.run.load(Ordering::Relaxed) as u8,
        s.capturing.load(Ordering::Relaxed) as u8,
        s.wifi_up.load(Ordering::Relaxed) as u8,
        s.sntp_synced.load(Ordering::Relaxed) as u8,
        s.epoch.load(Ordering::Relaxed),
        s.packets_queued.load(Ordering::Relaxed),
        s.packets_sent.load(Ordering::Relaxed),
        s.kbytes_sent.load(Ordering::Relaxed),
        ring.len(),
        ring.nslots(),
        s.dropped_frames.load(Ordering::Relaxed),
        s.dma_overflows.load(Ordering::Relaxed),
        s.last_http_status.load(Ordering::Relaxed),
        s.posts_failed.load(Ordering::Relaxed),
        if s.token_rejected.load(Ordering::Relaxed) { " TOKEN_REJECTED" } else { "" }
    );
}

fn handle(line: &str, store: &config::Store, status: &Status) {
    match console::parse(line) {
        Ok(Command::Help) => println!("{}", console::HELP),
        Ok(Command::Show) => config::print(&store.load()),
        Ok(Command::Status) => println!("PACAL run={} capturing={}", status.run.load(Ordering::SeqCst) as u8, status.capturing.load(Ordering::SeqCst) as u8),
        Ok(Command::Start) => {
            status.run.store(true, Ordering::SeqCst);
            println!("PACAL streaming requested (USB supply check, then mic power on)");
        }
        Ok(Command::Stop) => {
            status.run.store(false, Ordering::SeqCst);
            println!("PACAL stopping: mic power and clocks off");
        }
        Ok(Command::Reboot) => {
            status.run.store(false, Ordering::SeqCst);
            std::thread::sleep(Duration::from_millis(300));
            unsafe { esp_idf_svc::sys::esp_restart() };
        }
        Ok(Command::Erase) => match store.erase() {
            Ok(()) => println!("PACAL all settings erased; reboot"),
            Err(e) => println!("PACAL ERROR {e}"),
        },
        Ok(Command::Clear(k)) => match store.clear(k) {
            Ok(()) => println!("PACAL cleared {}; reboot to apply", k.nvs()),
            Err(e) => println!("PACAL ERROR {e}"),
        },
        Ok(Command::Set(k, v)) => {
            let r = store.set(k, &v);
            match r {
                Ok(()) => {
                    let shown = match (&k, &v) {
                        (Key::Pass | Key::Token, Value::Text(t)) => console::mask(t),
                        (_, Value::Text(t)) => t.clone(),
                        (_, Value::Portmap(m)) => format!("{m:?}"),
                        (_, Value::Decim(d)) => d.to_string(),
                        (_, Value::Bool(b)) => b.to_string(),
                    };
                    println!("PACAL saved {} = {shown}; reboot to apply", k.nvs());
                }
                Err(e) => println!("PACAL ERROR {e}"),
            }
        }
        Err(e) if e.is_empty() => {}
        Err(e) => println!("PACAL ERROR {e}"),
    }
}
