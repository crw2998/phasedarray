//! Wi-Fi station and SNTP (core 0). Reconnects forever; publishes link and
//! time-sync state for the capture (wall-clock stamps) and uplink tasks.

use crate::{config::Config, Status};
use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::cpu::Core;
use esp_idf_svc::hal::modem::Modem;
use esp_idf_svc::hal::task::thread::ThreadSpawnConfiguration;
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use esp_idf_svc::sntp::{EspSntp, SyncStatus};
use esp_idf_svc::wifi::{AuthMethod, BlockingWifi, ClientConfiguration, Configuration, EspWifi};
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
            if let Err(e) = run(modem, sysloop, nvs, cfg, status) {
                println!("PACAL Wi-Fi task ended: {e}");
            }
        })
        .expect("net thread");
    ThreadSpawnConfiguration::default().set().expect("thread config");
}

fn run(modem: Modem<'static>, sysloop: EspSystemEventLoop, nvs: EspDefaultNvsPartition, cfg: Config, status: Arc<Status>) -> Result<(), String> {
    if cfg.ssid.is_empty() {
        println!("PACAL Wi-Fi: no ssid set (set ssid <name>, set pass <password>, reboot)");
        return Ok(());
    }
    let e = |e: esp_idf_svc::sys::EspError| e.to_string();
    let mut wifi = BlockingWifi::wrap(EspWifi::new(modem, sysloop.clone(), Some(nvs)).map_err(e)?, sysloop).map_err(e)?;
    let client = ClientConfiguration {
        ssid: cfg.ssid.as_str().try_into().map_err(|_| "ssid too long".to_string())?,
        password: cfg.pass.as_str().try_into().map_err(|_| "password too long".to_string())?,
        auth_method: if cfg.pass.is_empty() { AuthMethod::None } else { AuthMethod::WPA2Personal },
        ..Default::default()
    };
    wifi.set_configuration(&Configuration::Client(client)).map_err(e)?;
    wifi.start().map_err(e)?;
    // No modem sleep: steady upload throughput and latency.
    unsafe { esp_idf_svc::sys::esp_wifi_set_ps(esp_idf_svc::sys::wifi_ps_type_t_WIFI_PS_NONE) };
    let mut sntp: Option<EspSntp<'static>> = None;
    let mut ever_synced = false;
    loop {
        if !wifi.is_connected().unwrap_or(false) {
            status.wifi_up.store(false, Ordering::SeqCst);
            match wifi.connect().and_then(|_| wifi.wait_netif_up()) {
                Ok(()) => {
                    let ip = wifi.wifi().sta_netif().get_ip_info().map(|i| i.ip.to_string()).unwrap_or_default();
                    let rssi = {
                        let mut ap: esp_idf_svc::sys::wifi_ap_record_t = Default::default();
                        if unsafe { esp_idf_svc::sys::esp_wifi_sta_get_ap_info(&mut ap) } == 0 { ap.rssi as i32 } else { 0 }
                    };
                    println!("PACAL Wi-Fi connected to '{}', IP {ip}, RSSI {rssi} dBm", cfg.ssid);
                    status.wifi_up.store(true, Ordering::SeqCst);
                }
                Err(err) => {
                    println!("PACAL Wi-Fi connect failed: {err}; retrying in 5 s");
                    let _ = wifi.disconnect();
                    std::thread::sleep(Duration::from_secs(5));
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
                println!("PACAL SNTP synced; packets now carry wall-clock stamps");
            }
            status.sntp_synced.store(ever_synced && year_ok, Ordering::SeqCst);
        }
        std::thread::sleep(Duration::from_secs(1));
    }
}
