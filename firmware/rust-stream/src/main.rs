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
//! * capture reader (core 1, priority 20): native_pdm_read -> internal-RAM
//!   block queue.
//! * capture processor (core 1, priority 15): block queue -> halfband ->
//!   packetizer -> PSRAM ring.
//! * uplink (core 0): ring -> HTTPS POST /api/ingest, keep-alive, retry.
//! * net (core 0): Wi-Fi station + SNTP.
//! * telemetry: status JSON posted by the uplink every 2 s (and right after
//!   ERROR/WARN lines and capture stops) to `{base}/api/ingest/status`.

#[macro_use]
mod telemetry;
mod capture;
mod config;
mod console_io;
mod bench;
mod env;
mod net;
mod power;
mod ring;
mod sock;
mod uplink;
mod ws;

use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::peripherals::Peripherals;
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use pacal_fw_logic::console::{self, Command, Key, Supply, Value};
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
    /// Wi-Fi initialised (its internal RAM taken) or not configured.
    pub net_ready: AtomicBool,
    /// Console `scan`: the net task lists the networks in range.
    pub scan_requested: AtomicBool,
    /// Packets the server rejected as malformed (dropped after isolation).
    pub packets_rejected: AtomicU32,
    pub queue_overflows: AtomicU32,
    /// capture::StopCause of the latest stop.
    pub last_stop: AtomicU32,
    pub queue_cap: AtomicU32,
    pub queue_internal: AtomicU32,
    // Windowed since the previous periodic STATUS line (reset there).
    /// Longest interval between consecutive native_pdm_read returns.
    pub read_gap_max_us: AtomicU32,
    /// Longest processing step (one DMA block; the block that completes a
    /// packet includes halfband, Rice coding and the ring copy).
    pub proc_max_us: AtomicU32,
    pub proc_busy_us: AtomicU32,
    /// Deepest block-queue fill.
    pub queue_max: AtomicU32,
    /// Per-packet processing (packetizer PacketTiming): count, sums and
    /// maxima of halfband, Rice coding (and its longest channel step), CRC +
    /// header, ring copy.
    pub pkt_n: AtomicU32,
    pub pkt_decim_sum: AtomicU32,
    pub pkt_decim_max: AtomicU32,
    pub pkt_enc_sum: AtomicU32,
    pub pkt_enc_max: AtomicU32,
    pub pkt_enc_step_max: AtomicU32,
    pub pkt_fin_sum: AtomicU32,
    pub pkt_fin_max: AtomicU32,
    pub pkt_ring_sum: AtomicU32,
    pub pkt_ring_max: AtomicU32,
    /// Latest CC measurement (pre-capture gate, in-capture check or idle
    /// reading): range in mV, in the bench window, phase, when (ms since boot).
    pub cc_lo_mv: AtomicI32,
    pub cc_med_mv: AtomicI32,
    pub cc_hi_mv: AtomicI32,
    /// CC samples outside the window in in-capture checks whose median
    /// passed (Wi-Fi TX dips): counted, not logged. Cumulative since boot.
    pub cc_outliers: AtomicU32,
    pub cc_ok: AtomicBool,
    pub cc_phase: AtomicU32,
    pub cc_at_ms: AtomicU32,
    pub cc_valid: AtomicBool,
    /// Main loop stopped capture on the in-capture CC check.
    pub cc_stop: AtomicBool,
    /// Last Wi-Fi disconnect: reason code (0: none yet), RSSI, count.
    pub wifi_disc_reason: AtomicU32,
    pub wifi_disc_rssi: AtomicI32,
    pub wifi_disc_count: AtomicU32,
    /// Start (ms since boot) of the current STATUS timing window.
    pub status_window_ms: AtomicU32,
    /// `supply` setting (Supply::to_u8): configured (console `set supply`,
    /// used at the next start) and active (latched by the capture gate).
    pub supply_cfg: AtomicU32,
    pub supply_active: AtomicU32,
    /// Uplink: WebSocket streaming (else HTTPS POST), connections made,
    /// failed attempts, last ping RTT, packet length.
    pub uplink_ws: AtomicBool,
    pub ws_connects: AtomicU32,
    pub ws_failures: AtomicU32,
    pub ws_rtt_ms: AtomicU32,
    pub pkt_ms: AtomicU32,
    /// BMP388 (env.rs): latest temperature / pressure (f32 bits), when,
    /// valid; first reading after boot (before Wi-Fi).
    pub env_valid: AtomicBool,
    pub env_temp_c: AtomicU32,
    pub env_p_pa: AtomicU32,
    pub env_at_ms: AtomicU32,
    pub env_boot_valid: AtomicBool,
    pub env_boot_c: AtomicU32,
    pub env_boot_at_ms: AtomicU32,
    /// Test hook: noise peak replacing the mic audio (0: off), and the time
    /// spent generating it (excluded from proc_busy_us).
    pub test_noise_peak: AtomicU32,
    pub test_gen_us: AtomicU32,
    /// Rice coder (console `encoder`): EncoderMode as u8 (fast, dual, ref).
    pub encoder_mode: AtomicU32,
    /// Core-0 split helper: busy time this STATUS window, packets done.
    pub helper_busy_us: AtomicU32,
    /// kB sent at the previous periodic STATUS (upload rate).
    pub kb_at_last_status: AtomicU32,
}

impl Status {
    /// The supply mode whose CC window is in force: the latched one while
    /// capturing, else the configured one (next start).
    pub fn supply(&self) -> Supply {
        let v = if self.capturing.load(Ordering::SeqCst) { &self.supply_active } else { &self.supply_cfg };
        Supply::from_u8(v.load(Ordering::SeqCst) as u8)
    }
}

fn main() {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();
    // Safe outputs first: mic power off, clocks disabled.
    power::safe_init();
    // Console on UART0 (primary) + USB-Serial-JTAG (secondary), both inputs.
    let mut console_in = console_io::ConsoleInputs::new();

    let peripherals = Peripherals::take().expect("peripherals");
    let sysloop = EspSystemEventLoop::take().expect("event loop");
    let nvs_part = EspDefaultNvsPartition::take().expect("nvs partition");
    let store = config::Store::new(nvs_part.clone()).expect("nvs namespace");
    let cfg = store.load();
    let adc = power::Adc::new();

    let boot_id = unsafe { esp_idf_svc::sys::esp_random() };
    println!("\nPACAL READY firmware {} boot_id {boot_id:08x}; mic power and clocks off", telemetry::fw());
    println!("PACAL PSRAM {} bytes; {}", unsafe { esp_idf_svc::sys::esp_psram_get_size() }, if adc.calibrated() { "CC ADC calibrated" } else { "CC ADC NOT calibrated: capture will be refused" });
    config::print(&cfg);
    if cfg.token.is_empty() || cfg.ssid.is_empty() {
        println!("PACAL NOTE provision with: set ssid <name> / set pass <password> / set token <token> / reboot (type help)");
    }

    let status = Arc::new(Status::default());
    status.supply_cfg.store(cfg.supply.to_u8() as u32, Ordering::SeqCst);
    status.pkt_ms.store(cfg.pktms, Ordering::Relaxed);
    status.supply_active.store(cfg.supply.to_u8() as u32, Ordering::SeqCst);
    let fpp = pacal_fw_logic::packetizer::Packetizer::frames_per_packet_for(cfg.decim, cfg.pktms);
    let ring = Arc::new(ring::Ring::new(fpp));
    println!(
        "PACAL ring {} slots x {} bytes in {} ({} ms packets, {:.1} s)",
        ring.nslots(),
        ring.slot_bytes(),
        if ring.in_psram() { "PSRAM" } else { "internal RAM (PSRAM missing!)" },
        cfg.pktms,
        ring.nslots() as f64 * cfg.pktms as f64 / 1000.0
    );

    // BMP388 boot reading before Wi-Fi starts warming the board.
    let mut env_sensor = env::Env::start(&status, peripherals.i2c0, peripherals.pins.gpio1, peripherals.pins.gpio2);
    net::spawn(peripherals.modem, sysloop, nvs_part, cfg.clone(), status.clone());
    uplink::spawn(cfg.clone(), boot_id, ring.clone(), status.clone());
    capture::spawn(cfg.clone(), boot_id, ring.clone(), status.clone(), adc.clone());

    if cfg.autostart {
        println!("PACAL autostart: streaming requested");
        status.run.store(true, Ordering::SeqCst);
    }

    // Main loop: console, BOOT button, periodic supply check and status.
    let mut boot_pressed_at: Option<u64> = None;
    let mut ignore_boot_until_release = false;
    let mut last_cc_check = now_ms();
    let mut last_idle_cc = 0u64;
    let mut last_status = now_ms();
    let mut status_window_start = now_ms();
    loop {
        // Console lines from UART0 and USB-Serial-JTAG (never blocks).
        for l in console_in.poll() {
            match l {
                Ok(line) => handle(&line, &store, &status, &ring),
                // Console errors stay on the console (not in telemetry).
                Err(e) => println!("PACAL ERROR {e}"),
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
                if run {
                    status.cc_stop.store(false, Ordering::SeqCst);
                }
                status.run.store(run, Ordering::SeqCst);
                ignore_boot_until_release = true;
            }
        }
        // While capturing, re-check the USB supply every 5 s (the same CC
        // bench window the power test and capture bring-up use). A failed
        // check is re-sampled up to 3 more times over ~0.3 s; capture stops
        // only if all four fail.
        if status.capturing.load(Ordering::SeqCst) && now - last_cc_check > 5000 {
            last_cc_check = now;
            let window = Supply::from_u8(status.supply_active.load(Ordering::SeqCst) as u8).cc_window_mv();
            let (ok, last, outliers) = adc.cc_capture_check(window);
            status.cc_outliers.fetch_add(outliers, Ordering::Relaxed);
            telemetry::record_cc(&status, telemetry::CC_CAPTURE, &last);
            if !ok {
                let last = match &last {
                    Ok(st) => format!("last median {} mV, min {}, max {}", st.med_mv, st.min_mv, st.max_mv),
                    Err(e) => format!("last: {e}"),
                };
                log_error!("USB CC median outside the window while capturing (4 checks over ~0.4 s, {last}): stopping (mic power off)");
                status.cc_stop.store(true, Ordering::SeqCst);
                status.run.store(false, Ordering::SeqCst);
            }
        }
        // BMP388 about once a second (main loop only: never the capture threads).
        env_sensor.poll(&status);
        // While idle, a non-gating CC reading every ~2 s keeps the supply
        // voltage live in telemetry. It never starts or stops anything.
        if !status.run.load(Ordering::SeqCst) && !status.capturing.load(Ordering::SeqCst) && now - last_idle_cc >= 2000 {
            last_idle_cc = now;
            telemetry::record_cc(&status, telemetry::CC_IDLE, &adc.cc_stats_mv(16));
        }
        if now - last_status > 10_000 {
            last_status = now;
            if status.run.load(Ordering::SeqCst) || status.packets_queued.load(Ordering::Relaxed) > 0 {
                print_status(&status, &ring, Some(now - status_window_start));
                status_window_start = now;
                status.status_window_ms.store(now as u32, Ordering::Relaxed);
            }
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

/// Console `start` (and the web app's remote start): the capture reader
/// still applies the supply gate, the CC checks and /FAULT.
pub fn request_start(status: &Status) {
    status.cc_stop.store(false, Ordering::SeqCst);
    status.run.store(true, Ordering::SeqCst);
    println!("PACAL streaming requested (USB supply check, then mic power on)");
}

/// Console `stop` (and the web app's remote stop).
pub fn request_stop(status: &Status) {
    status.run.store(false, Ordering::SeqCst);
    println!("PACAL stopping: mic power and clocks off");
}

pub fn now_ms() -> u64 {
    (unsafe { esp_idf_svc::sys::esp_timer_get_time() } / 1000) as u64
}

/// One STATUS line. `window_ms`: the periodic print, which also resets the
/// windowed timing maxima; None (console `status`) leaves them running.
fn print_status(s: &Status, ring: &ring::Ring, window_ms: Option<u64>) {
    let take = |a: &AtomicU32| if window_ms.is_some() { a.swap(0, Ordering::Relaxed) } else { a.load(Ordering::Relaxed) };
    let kb_now = s.kbytes_sent.load(Ordering::Relaxed);
    let up = match window_ms {
        Some(w) if w > 0 => {
            let prev = s.kb_at_last_status.swap(kb_now, Ordering::Relaxed);
            format!("{:.1}", kb_now.saturating_sub(prev) as f64 * 1000.0 / w as f64)
        }
        _ => "-".into(),
    };
    let gen = take(&s.test_gen_us);
    let helper = take(&s.helper_busy_us);
    let helper_load = match window_ms {
        Some(w) if w > 0 => format!("{}%", helper as u64 / 10 / w),
        _ => "-".into(),
    };
    let test = s.test_noise_peak.load(Ordering::Relaxed);
    let gap = take(&s.read_gap_max_us);
    let proc = take(&s.proc_max_us);
    let busy = take(&s.proc_busy_us) as u64;
    let qmax = take(&s.queue_max);
    let n = take(&s.pkt_n).max(1);
    let avg_max = |sum: &AtomicU32, max: &AtomicU32| format!("{}/{}", take(sum) / n, take(max));
    let pkt = format!(
        "pkt_decim_us={} pkt_encode_us={} pkt_step_max_us={} pkt_crc_us={} pkt_ring_us={}",
        avg_max(&s.pkt_decim_sum, &s.pkt_decim_max),
        avg_max(&s.pkt_enc_sum, &s.pkt_enc_max),
        take(&s.pkt_enc_step_max),
        avg_max(&s.pkt_fin_sum, &s.pkt_fin_max),
        avg_max(&s.pkt_ring_sum, &s.pkt_ring_max)
    );
    let load = match window_ms {
        Some(w) if w > 0 => format!("{}%", busy / 10 / w),
        _ => "-".into(),
    };
    use esp_idf_svc::sys::{heap_caps_get_free_size, heap_caps_get_minimum_free_size, MALLOC_CAP_INTERNAL};
    let (int_free, int_min) = unsafe { (heap_caps_get_free_size(MALLOC_CAP_INTERNAL), heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL)) };
    println!(
        "PACAL STATUS run={} capturing={} up_kBps={up} test_noise={test} test_gen_us={gen} encoder={} helper_load={helper_load} temp_c={} p_hpa={} supply_mode={} uplink={} ws_conn={} ws_fail={} rtt_ms={} ring_age_ms={} pktms={} wifi={} sntp={} epoch={} queued={} sent={} ({} kB) ring={}/{} dropped_frames={} dma_overflows={} queue_overflows={} last_stop={} http={} failed_posts={} rejected={} cc_mv={}..{}/{} cc_med_mv={} cc_outliers={} | read_gap_max_us={} proc_max_us={} proc_load={} queue_max={}/{} {pkt} int_free_kb={} int_min_kb={}{}",
        s.run.load(Ordering::Relaxed) as u8,
        s.capturing.load(Ordering::Relaxed) as u8,
        pacal_fw_logic::console::EncoderMode::from_u8(s.encoder_mode.load(Ordering::Relaxed) as u8).name(),
        env::current(s).map_or("-".to_string(), |(t, _, _)| format!("{t:.2}")),
        env::current(s).map_or("-".to_string(), |(_, p, _)| format!("{:.2}", p / 100.0)),
        s.supply().name(),
        if s.uplink_ws.load(Ordering::Relaxed) { "ws" } else { "post" },
        s.ws_connects.load(Ordering::Relaxed),
        s.ws_failures.load(Ordering::Relaxed),
        s.ws_rtt_ms.load(Ordering::Relaxed),
        ring.age_ms(),
        s.pkt_ms.load(Ordering::Relaxed),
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
        s.queue_overflows.load(Ordering::Relaxed),
        capture::StopCause::name(s.last_stop.load(Ordering::Relaxed)),
        s.last_http_status.load(Ordering::Relaxed),
        s.posts_failed.load(Ordering::Relaxed),
        s.packets_rejected.load(Ordering::Relaxed),
        s.cc_lo_mv.load(Ordering::Relaxed),
        s.cc_hi_mv.load(Ordering::Relaxed),
        telemetry::cc_phase_name(s.cc_phase.load(Ordering::Relaxed)),
        s.cc_med_mv.load(Ordering::Relaxed),
        s.cc_outliers.load(Ordering::Relaxed),
        gap,
        proc,
        load,
        qmax,
        s.queue_cap.load(Ordering::Relaxed),
        int_free / 1024,
        int_min / 1024,
        if s.token_rejected.load(Ordering::Relaxed) { " TOKEN_REJECTED" } else { "" }
    );
}

fn handle(line: &str, store: &config::Store, status: &Status, ring: &ring::Ring) {
    match console::parse(line) {
        Ok(Command::Help) => println!("{}", console::HELP),
        Ok(Command::Show) => config::print(&store.load()),
        Ok(Command::Status) => print_status(status, ring, None),
        Ok(Command::Bootloader) => {
            // Same path as `stop`: the reader stops the PDM driver, mic power
            // and clocks off; then the outputs are forced safe again.
            status.run.store(false, Ordering::SeqCst);
            println!("PACAL stopping: mic power and clocks off");
            let t0 = now_ms();
            while (status.capturing.load(Ordering::SeqCst) || now_ms() - t0 < 300) && now_ms() - t0 < 3000 {
                std::thread::sleep(Duration::from_millis(10));
            }
            power::safe_init();
            net::disconnect_before_restart();
            println!("PACAL entering ROM download mode");
            console_io::reboot_to_download_mode();
        }
        Ok(Command::Env) => match env::current(status) {
            Some((t, p, age)) => {
                let boot = env::boot(status).map_or(String::new(), |(b, at)| format!("; at boot {b:.2} C ({:.1} s after reset, before Wi-Fi)", at as f64 / 1000.0));
                println!(
                    "PACAL ENV {t:.2} C (board sensor, reads above room air), {p:.0} Pa ({:.2} hPa), {:.1} s old; uptime {:.0} s{boot}",
                    p / 100.0,
                    age as f64 / 1000.0,
                    now_ms() as f64 / 1000.0
                );
            }
            None => println!("PACAL ENV BMP388 not available"),
        },
        Ok(Command::Test(peak)) => {
            let p = peak.unwrap_or(0) as u32;
            status.test_noise_peak.store(p, Ordering::Relaxed);
            if p > 0 {
                log_warn!("TEST: mic audio replaced by uniform noise, peak {p} (test off to stop)");
            } else {
                log_info!("TEST: mic audio restored");
            }
        }
        Ok(Command::Encoder(mode)) => {
            status.encoder_mode.store(mode.to_u8() as u32, Ordering::Relaxed);
            println!("PACAL encoder for new packets: {}", mode.name());
        }
        Ok(Command::Bench) => bench::run(),
        Ok(Command::Scan) => {
            status.scan_requested.store(true, Ordering::SeqCst);
            println!("PACAL Wi-Fi scan requested (a few seconds)");
        }
        Ok(Command::Start) => request_start(status),
        Ok(Command::Stop) => request_stop(status),
        Ok(Command::Reboot) => {
            status.run.store(false, Ordering::SeqCst);
            std::thread::sleep(Duration::from_millis(300));
            net::disconnect_before_restart();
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
                        (_, Value::Supply(m)) => format!("{} (CC gate {}..{} mV)", m.name(), m.cc_window_mv().0, m.cc_window_mv().1),
                        (_, Value::Pktms(ms)) => format!("{ms} ms"),
                        (_, Value::Wifips(v)) => (if *v == 1 { "min" } else { "none" }).to_string(),
                    };
                    if let Value::Supply(m) = v {
                        // Takes effect at the next start, no reboot needed.
                        status.supply_cfg.store(m.to_u8() as u32, Ordering::SeqCst);
                        println!("PACAL saved {} = {shown}; applies at the next start", k.nvs());
                    } else {
                        println!("PACAL saved {} = {shown}; reboot to apply", k.nvs());
                    }
                }
                Err(e) => println!("PACAL ERROR {e}"),
            }
        }
        Err(e) if e.is_empty() => {}
        Err(e) => println!("PACAL ERROR {e}"),
    }
}
