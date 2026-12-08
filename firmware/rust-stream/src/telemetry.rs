//! Console event lines and device telemetry.
//!
//! `log_error!`, `log_warn!` and `log_info!` print a `PACAL ...` line (with
//! `ERROR `/`WARN ` as before) and also keep it in a 16-entry ring that every
//! status post carries. ERROR/WARN lines and capture stops ask the uplink
//! for an immediate post (at most one per 250 ms). The status body is built
//! here from the shared counters; it never contains the token, Wi-Fi password
//! or SSID.

use crate::capture::StopCause;
use crate::{net, now_ms, ring::Ring, Status};
use esp_idf_svc::sys;
use pacal_fw_logic::cc::CcStats;
use pacal_fw_logic::telemetry::{Json, Level, LogRing};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

static LOG: Mutex<LogRing> = Mutex::new(LogRing::new());
/// Set by ERROR/WARN lines and capture stops: post status soon.
pub static URGENT: AtomicBool = AtomicBool::new(false);

/// Firmware identification: crate version + git short sha (`-dirty` if the
/// firmware sources had uncommitted changes when built).
pub fn fw() -> &'static str {
    concat!(env!("CARGO_PKG_VERSION"), "+", env!("PACAL_GIT_SHA"))
}

/// Print `PACAL <prefix><msg>` and keep `msg` in the telemetry log.
pub fn event(level: Level, urgent: bool, msg: String) {
    let prefix = match level {
        Level::Error => "ERROR ",
        Level::Warn => "WARN ",
        Level::Info => "",
    };
    println!("PACAL {prefix}{msg}");
    if let Ok(mut l) = LOG.lock() {
        l.push(now_ms(), level, &msg);
    }
    if urgent {
        URGENT.store(true, Ordering::SeqCst);
    }
}

#[macro_export]
macro_rules! log_error {
    ($($a:tt)*) => { $crate::telemetry::event(pacal_fw_logic::telemetry::Level::Error, true, format!($($a)*)) };
}
#[macro_export]
macro_rules! log_warn {
    ($($a:tt)*) => { $crate::telemetry::event(pacal_fw_logic::telemetry::Level::Warn, true, format!($($a)*)) };
}
#[macro_export]
macro_rules! log_info {
    ($($a:tt)*) => { $crate::telemetry::event(pacal_fw_logic::telemetry::Level::Info, false, format!($($a)*)) };
}

/// CC measurement phase (Status::cc_phase).
pub const CC_IDLE: u32 = 0;
pub const CC_GATE: u32 = 1;
pub const CC_CAPTURE: u32 = 2;

pub fn cc_phase_name(p: u32) -> &'static str {
    match p {
        CC_GATE => "gate",
        CC_CAPTURE => "capture",
        _ => "idle",
    }
}

/// Record a CC measurement for STATUS and telemetry.
/// `ok`: the gate is strict (all samples in the window); the in-capture
/// check and the idle reading judge the median.
pub fn record_cc(status: &Status, phase: u32, r: &Result<CcStats, String>) {
    let window = status.supply().cc_window_mv();
    let (lo, med, hi, ok) = match r {
        Ok(st) => (st.min_mv, st.med_mv, st.max_mv, if phase == CC_GATE { st.all_in(window) } else { st.median_in(window) }),
        Err(_) => (0, 0, 0, false),
    };
    status.cc_lo_mv.store(lo, Ordering::Relaxed);
    status.cc_med_mv.store(med, Ordering::Relaxed);
    status.cc_hi_mv.store(hi, Ordering::Relaxed);
    status.cc_ok.store(ok, Ordering::Relaxed);
    status.cc_phase.store(phase, Ordering::Relaxed);
    status.cc_at_ms.store(now_ms() as u32, Ordering::Relaxed);
    status.cc_valid.store(true, Ordering::Relaxed);
}

/// The JSON body of `POST {base}/api/ingest/status`.
pub fn body(s: &Status, ring: &Ring, boot_id: u32, sent_bytes: u64, remote: &pacal_fw_logic::remote::Remote) -> String {
    let r = Ordering::Relaxed;
    let now = now_ms();
    let mut j = Json::new();
    j.str("fw", fw()).num("boot_id", boot_id).num("uptime_ms", now);
    j.bool("run", s.run.load(r)).bool("capturing", s.capturing.load(r));
    j.str("stop_reason", StopCause::name(s.last_stop.load(r)));
    // Uplink transport and latency.
    j.str("uplink_transport", if s.uplink_ws.load(r) { "ws" } else { "post" })
        .num("ws_connects", s.ws_connects.load(r))
        .num("ws_failures", s.ws_failures.load(r))
        .num("ws_rtt_ms", s.ws_rtt_ms.load(r))
        .num("ring_age_ms", ring.age_ms())
        .num("pkt_ms", s.pkt_ms.load(r))
        .num("test_noise_peak", s.test_noise_peak.load(r))
        .str("encoder", pacal_fw_logic::console::EncoderMode::from_u8(s.encoder_mode.load(r) as u8).name());
    // Remote start/stop: the last command id run this boot (0: none).
    j.num("cmd_ack", remote.ack());
    if let Some(res) = remote.result() {
        j.str("cmd_result", res);
    }
    j.num("epoch", s.epoch.load(r))
        .num("dma_overflows", s.dma_overflows.load(r))
        .num("queue_overflows", s.queue_overflows.load(r))
        .num("dropped_frames", s.dropped_frames.load(r))
        .num("queued", s.packets_queued.load(r))
        .num("sent", s.packets_sent.load(r))
        .num("sent_bytes", sent_bytes)
        .num("rejected", s.packets_rejected.load(r))
        .num("ring_used", ring.len())
        .num("ring_cap", ring.nslots())
        .num("http_last", s.last_http_status.load(r))
        .num("failed_posts", s.posts_failed.load(r))
        .bool("sntp", s.sntp_synced.load(r));
    // Wi-Fi: live values of the associated AP (no SSID).
    let connected = s.wifi_up.load(r);
    j.obj(Some("wifi")).bool("connected", connected);
    let mut ap: sys::wifi_ap_record_t = Default::default();
    if connected && unsafe { sys::esp_wifi_sta_get_ap_info(&mut ap) } == 0 {
        j.num("rssi", ap.rssi).num("channel", ap.primary).str("auth", net::authmode_name(ap.authmode));
    }
    let reason = s.wifi_disc_reason.load(r);
    if reason != 0 {
        j.str("disconnect_reason", &format!("{} ({reason})", net::reason_name(reason as u16)));
    }
    j.end_obj();
    if s.cc_valid.load(r) {
        let age = now.saturating_sub(s.cc_at_ms.load(r) as u64);
        j.obj(Some("cc"))
            .num("lo_mv", s.cc_lo_mv.load(r))
            .num("med_mv", s.cc_med_mv.load(r))
            .num("hi_mv", s.cc_hi_mv.load(r))
            .bool("ok", s.cc_ok.load(r))
            .str("phase", cc_phase_name(s.cc_phase.load(r)))
            .num("age_ms", age)
            .end_obj();
    }
    // The window in force: the latched one while capturing, else the
    // configured one (used at the next start).
    let supply = s.supply();
    let (wmin, wmax) = supply.cc_window_mv();
    j.str("supply_mode", supply.name());
    j.num("cc_outliers", s.cc_outliers.load(r));
    j.nums("cc_window_mv", &[wmin as i64, wmax as i64]);
    // BMP388: board temperature (above room air once warm; the server holds
    // the offset), pressure, age; the boot reading before Wi-Fi.
    match crate::env::current(s) {
        Some((t, p, age)) => {
            j.obj(Some("env")).float("temp_c", t as f64, 2).float("pressure_pa", p as f64, 1).num("age_ms", age);
            if let Some((b, at)) = crate::env::boot(s) {
                j.float("temp_boot_c", b as f64, 2).num("boot_at_ms", at);
            }
            j.end_obj();
        }
        None => {
            j.null("env");
        }
    }
    j.bool("fault_ok", crate::power::fault_ok());
    use sys::{heap_caps_get_free_size, heap_caps_get_minimum_free_size, MALLOC_CAP_INTERNAL, MALLOC_CAP_SPIRAM};
    unsafe {
        j.num("heap_free", heap_caps_get_free_size(MALLOC_CAP_INTERNAL))
            .num("heap_min", heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL))
            .num("psram_free", heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    }
    // Maxima of the current STATUS window (reset with each 10 s STATUS line).
    j.obj(Some("timing"))
        .num("read_gap_max_us", s.read_gap_max_us.load(r))
        .num("proc_max_us", s.proc_max_us.load(r))
        .num("proc_busy_us", s.proc_busy_us.load(r))
        .num("queue_max", s.queue_max.load(r))
        .num("queue_cap", s.queue_cap.load(r))
        .num("queue_internal", s.queue_internal.load(r))
        .num("window_ms", now.saturating_sub(s.status_window_ms.load(r) as u64));
    // Per 100 ms packet over the same window: average and maximum.
    let n = s.pkt_n.load(r);
    j.num("pkt_n", n);
    let d = n.max(1);
    for (name, sum, max) in [
        ("decim", &s.pkt_decim_sum, &s.pkt_decim_max),
        ("encode", &s.pkt_enc_sum, &s.pkt_enc_max),
        ("crc", &s.pkt_fin_sum, &s.pkt_fin_max),
        ("ring", &s.pkt_ring_sum, &s.pkt_ring_max),
    ] {
        j.num(&format!("pkt_{name}_us_avg"), sum.load(r) / d).num(&format!("pkt_{name}_us_max"), max.load(r));
    }
    j.num("pkt_step_max_us", s.pkt_enc_step_max.load(r));
    j.end_obj();
    if let Ok(l) = LOG.lock() {
        j.log(&l);
    }
    j.finish()
}
