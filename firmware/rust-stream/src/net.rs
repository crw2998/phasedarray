//! Wi-Fi station and SNTP (core 0). Reconnects forever; publishes link and
//! time-sync state for the capture (wall-clock stamps) and uplink tasks.
//!
//! The Wi-Fi driver keeps its configuration in RAM (`WIFI_STORAGE_RAM`): the
//! credentials come from our own NVS namespace at every boot, and the
//! driver's default NVS copy would write flash on every connect, which stalls
//! the caches of both cores while capture runs. The auth threshold is
//! unchanged (WPA2-Personal minimum, so WPA2 and WPA3-SAE networks both
//! connect). Disconnect reasons are logged by name; `scan` lists networks.

use crate::{config::Config, Status};
use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::cpu::Core;
use esp_idf_svc::hal::modem::Modem;
use esp_idf_svc::hal::task::thread::ThreadSpawnConfiguration;
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use esp_idf_svc::sntp::{EspSntp, SyncStatus};
use esp_idf_svc::sys;
use esp_idf_svc::wifi::{AuthMethod, BlockingWifi, ClientConfiguration, Configuration, EspWifi, WifiEvent};
use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

pub fn spawn(modem: Modem<'static>, sysloop: EspSystemEventLoop, nvs: EspDefaultNvsPartition, cfg: Config, status: Arc<Status>) {
    ThreadSpawnConfiguration { name: Some(c"pacal-net"), stack_size: 10 * 1024, priority: 8, pin_to_core: Some(Core::Core0), ..Default::default() }
        .set()
        .expect("thread config");
    std::thread::Builder::new()
        .stack_size(10 * 1024)
        .spawn(move || {
            let st = status.clone();
            if let Err(e) = run(modem, sysloop, nvs, cfg, status) {
                log_error!("Wi-Fi task ended: {e}");
            }
            st.net_ready.store(true, Ordering::SeqCst);
        })
        .expect("net thread");
    ThreadSpawnConfiguration::default().set().expect("thread config");
}

/// esp_wifi `wifi_err_reason_t` names (ESP-IDF v5.5).
pub fn reason_name(r: u16) -> &'static str {
    match r {
        1 => "UNSPECIFIED",
        2 => "AUTH_EXPIRE",
        3 => "AUTH_LEAVE",
        4 => "ASSOC_EXPIRE",
        5 => "ASSOC_TOOMANY",
        6 => "NOT_AUTHED",
        7 => "NOT_ASSOCED",
        8 => "ASSOC_LEAVE",
        9 => "ASSOC_NOT_AUTHED",
        10 => "DISASSOC_PWRCAP_BAD",
        11 => "DISASSOC_SUPCHAN_BAD",
        12 => "BSS_TRANSITION_DISASSOC",
        13 => "IE_INVALID",
        14 => "MIC_FAILURE",
        15 => "4WAY_HANDSHAKE_TIMEOUT",
        16 => "GROUP_KEY_UPDATE_TIMEOUT",
        17 => "IE_IN_4WAY_DIFFERS",
        18 => "GROUP_CIPHER_INVALID",
        19 => "PAIRWISE_CIPHER_INVALID",
        20 => "AKMP_INVALID",
        21 => "UNSUPP_RSN_IE_VERSION",
        22 => "INVALID_RSN_IE_CAP",
        23 => "802_1X_AUTH_FAILED",
        24 => "CIPHER_SUITE_REJECTED",
        29 => "BAD_CIPHER_OR_AKM",
        34 => "MISSING_ACKS",
        36 => "STA_LEAVING",
        39 => "TIMEOUT",
        46 => "PEER_INITIATED",
        47 => "AP_INITIATED",
        49 => "INVALID_PMKID",
        200 => "BEACON_TIMEOUT",
        201 => "NO_AP_FOUND",
        202 => "AUTH_FAIL",
        203 => "ASSOC_FAIL",
        204 => "HANDSHAKE_TIMEOUT",
        205 => "CONNECTION_FAIL",
        206 => "AP_TSF_RESET",
        207 => "ROAMING",
        208 => "ASSOC_COMEBACK_TIME_TOO_LONG",
        209 => "SA_QUERY_TIMEOUT",
        210 => "NO_AP_FOUND_W_COMPATIBLE_SECURITY",
        211 => "NO_AP_FOUND_IN_AUTHMODE_THRESHOLD",
        212 => "NO_AP_FOUND_IN_RSSI_THRESHOLD",
        _ => "?",
    }
}

/// esp_wifi `wifi_auth_mode_t` (as reported for the connected AP).
pub fn authmode_name(a: u32) -> &'static str {
    match a {
        0 => "open",
        1 => "WEP",
        2 => "WPA-PSK",
        3 => "WPA2-PSK",
        4 => "WPA/WPA2-PSK",
        5 => "WPA2-Enterprise",
        6 => "WPA3-SAE",
        7 => "WPA2/WPA3-PSK",
        8 => "WAPI",
        9 => "OWE",
        10 => "WPA3-Ent-192",
        11 => "WPA3-EXT-PSK",
        12 => "WPA3-EXT-PSK-mixed",
        13 => "DPP",
        14 => "WPA3-Enterprise",
        15 => "WPA2/WPA3-Enterprise",
        16 => "WPA-Enterprise",
        _ => "?",
    }
}

fn auth_name(a: Option<AuthMethod>) -> String {
    match a {
        None => "?".into(),
        Some(AuthMethod::None) => "open".into(),
        Some(AuthMethod::WPA2Personal) => "WPA2-PSK".into(),
        Some(AuthMethod::WPAWPA2Personal) => "WPA/WPA2-PSK".into(),
        Some(AuthMethod::WPA3Personal) => "WPA3-SAE".into(),
        Some(AuthMethod::WPA2WPA3Personal) => "WPA2/WPA3-PSK".into(),
        Some(AuthMethod::WPA2Enterprise) => "WPA2-Enterprise".into(),
        Some(a) => format!("{a:?}"),
    }
}

fn scan(wifi: &mut BlockingWifi<EspWifi<'static>>) {
    match wifi.scan() {
        Ok(mut aps) => {
            aps.sort_by_key(|a| -(a.signal_strength as i32));
            println!("PACAL Wi-Fi scan: {} networks", aps.len());
            for a in aps {
                println!("PACAL   ch {:>2}  {:>4} dBm  {:<14} {}", a.channel, a.signal_strength, auth_name(a.auth_method), a.ssid);
            }
        }
        Err(e) => log_warn!("Wi-Fi scan failed: {e}"),
    }
}

fn run(modem: Modem<'static>, sysloop: EspSystemEventLoop, nvs: EspDefaultNvsPartition, cfg: Config, status: Arc<Status>) -> Result<(), String> {
    let e = |e: sys::EspError| e.to_string();
    let esp_wifi = EspWifi::new(modem, sysloop.clone(), Some(nvs)).map_err(e)?;
    // After esp_wifi_init (EspWifi::new), before any set_config.
    sys::esp!(unsafe { sys::esp_wifi_set_storage(sys::wifi_storage_t_WIFI_STORAGE_RAM) }).map_err(e)?;
    let mut wifi = BlockingWifi::wrap(esp_wifi, sysloop.clone()).map_err(e)?;
    // Runs on the system event task (2.3 kB stack): record only; this
    // thread prints (`report`).
    let st = status.clone();
    let _disconnects = sysloop
        .subscribe::<WifiEvent, _>(move |ev| {
            if let WifiEvent::StaDisconnected(d) = ev {
                st.wifi_disc_reason.store(d.reason() as u32, Ordering::Relaxed);
                st.wifi_disc_rssi.store(d.rssi() as i32, Ordering::Relaxed);
                st.wifi_disc_count.fetch_add(1, Ordering::Release);
            }
        })
        .map_err(e)?;
    let mut disc_seen = 0u32;
    let st = status.clone();
    let mut report = move || {
        let status = &*st;
        let n = status.wifi_disc_count.load(Ordering::Acquire);
        if n != disc_seen {
            let r = status.wifi_disc_reason.load(Ordering::Relaxed) as u16;
            let more = if n.wrapping_sub(disc_seen) > 1 { format!(" ({} disconnects since the last report)", n.wrapping_sub(disc_seen)) } else { String::new() };
            disc_seen = n;
            // No SSID: this line also goes to the telemetry log.
            log_warn!("Wi-Fi disconnected: reason {r} ({}), RSSI {} dBm{more}", reason_name(r), status.wifi_disc_rssi.load(Ordering::Relaxed));
        }
    };
    let configured = !cfg.ssid.is_empty();
    let client = if configured {
        ClientConfiguration {
            ssid: cfg.ssid.as_str().try_into().map_err(|_| "ssid too long".to_string())?,
            password: cfg.pass.as_str().try_into().map_err(|_| "password too long".to_string())?,
            auth_method: if cfg.pass.is_empty() { AuthMethod::None } else { AuthMethod::WPA2Personal },
            ..Default::default()
        }
    } else {
        ClientConfiguration::default()
    };
    wifi.set_configuration(&Configuration::Client(client)).map_err(e)?;
    wifi.start().map_err(e)?;
    status.net_ready.store(true, Ordering::SeqCst);
    // No modem sleep: steady upload throughput and latency.
    unsafe { sys::esp_wifi_set_ps(sys::wifi_ps_type_t_WIFI_PS_NONE) };
    if !configured {
        println!("PACAL Wi-Fi: no ssid set (scan; set ssid <name>, set pass <password>, reboot)");
    }
    let mut sntp: Option<EspSntp<'static>> = None;
    let mut ever_synced = false;
    loop {
        report();
        if status.scan_requested.swap(false, Ordering::SeqCst) {
            scan(&mut wifi);
        }
        if !configured {
            std::thread::sleep(Duration::from_millis(200));
            continue;
        }
        if !wifi.is_connected().unwrap_or(false) {
            status.wifi_up.store(false, Ordering::SeqCst);
            let r = wifi.connect().and_then(|_| wifi.wait_netif_up());
            report();
            match r {
                Ok(()) => {
                    let ip = wifi.wifi().sta_netif().get_ip_info().map(|i| i.ip.to_string()).unwrap_or_default();
                    let mut ap: sys::wifi_ap_record_t = Default::default();
                    let ok = unsafe { sys::esp_wifi_sta_get_ap_info(&mut ap) } == 0;
                    let (rssi, ch, auth) = if ok { (ap.rssi as i32, ap.primary, authmode_name(ap.authmode)) } else { (0, 0, "?") };
                    println!("PACAL Wi-Fi network '{}'", cfg.ssid);
                    log_info!("Wi-Fi connected, IP {ip}, channel {ch}, RSSI {rssi} dBm, {auth}");
                    status.wifi_up.store(true, Ordering::SeqCst);
                }
                Err(err) => {
                    log_warn!("Wi-Fi connect failed: {err}; retrying in 5 s");
                    let _ = wifi.disconnect();
                    for _ in 0..25 {
                        if status.scan_requested.swap(false, Ordering::SeqCst) {
                            scan(&mut wifi);
                        }
                        std::thread::sleep(Duration::from_millis(200));
                    }
                    continue;
                }
            }
        }
        if sntp.is_none() {
            sntp = EspSntp::new_default().ok();
        }
        if let Some(s) = &sntp {
            let year_ok = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs() > 1_735_689_600).unwrap_or(false);
            if s.get_sync_status() == SyncStatus::Completed && year_ok && !ever_synced {
                ever_synced = true;
                log_info!("SNTP synced; packets now carry wall-clock stamps");
            }
            status.sntp_synced.store(ever_synced && year_ok, Ordering::SeqCst);
        }
        std::thread::sleep(Duration::from_millis(250));
    }
}
