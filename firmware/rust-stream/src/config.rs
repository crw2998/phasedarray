//! Runtime configuration in NVS (namespace "pacal"). Set over the console;
//! never compiled in. `print` masks the password and token.

use esp_idf_svc::nvs::{EspDefaultNvsPartition, EspNvs, NvsDefault};
use pacal_fw_logic::console::{mask, Key, Supply, Value};
use std::sync::Mutex;

pub const DEFAULT_URL: &str = "https://phasedarray-cal.east.colewinstanley.com/api/ingest";
/// Identity: DMA slot k for port k. The physical mapping is NOT yet measured
/// (bringup/capture/VALIDATION.txt); measure it and `set portmap`.
pub const IDENTITY_PORTMAP: [u8; 8] = [0, 1, 2, 3, 4, 5, 6, 7];

#[derive(Clone, Debug)]
pub struct Config {
    pub ssid: String,
    pub pass: String,
    pub token: String,
    pub url: String,
    pub portmap: [u8; 8],
    pub portmap_measured: bool,
    pub decim: u8,
    pub autostart: bool,
    pub supply: Supply,
    /// Packet length, ms (20, 50, 100; default 20).
    pub pktms: u32,
    /// Wi-Fi power save: 0 none (default), 1 min modem sleep.
    pub wifips: u8,
}

pub struct Store {
    nvs: Mutex<EspNvs<NvsDefault>>,
}

impl Store {
    pub fn new(part: EspDefaultNvsPartition) -> Result<Self, esp_idf_svc::sys::EspError> {
        Ok(Self { nvs: Mutex::new(EspNvs::new(part, "pacal", true)?) })
    }

    pub fn load(&self) -> Config {
        let nvs = self.nvs.lock().unwrap();
        let mut b = [0u8; 256];
        let s = |k: &str, b: &mut [u8]| nvs.get_str(k, b).ok().flatten().map(str::to_string).unwrap_or_default();
        let ssid = s("ssid", &mut b);
        let pass = s("pass", &mut b);
        let token = s("token", &mut b);
        let url = s("url", &mut b);
        let mut pm = [0u8; 8];
        let portmap = nvs.get_blob("portmap", &mut pm).ok().flatten().and_then(|r| <[u8; 8]>::try_from(r).ok());
        let decim = nvs.get_u8("decim").ok().flatten().filter(|d| *d == 1 || *d == 2).unwrap_or(2);
        let autostart = nvs.get_u8("autostart").ok().flatten().unwrap_or(0) == 1;
        let supply = Supply::from_u8(nvs.get_u8("supply").ok().flatten().unwrap_or(0));
        let pktms = nvs.get_u8("pktms").ok().flatten().filter(|v| matches!(v, 20 | 50 | 100)).unwrap_or(20) as u32;
        let wifips = nvs.get_u8("wifips").ok().flatten().filter(|v| *v <= 1).unwrap_or(0);
        Config {
            ssid,
            pass,
            token,
            url: if url.is_empty() { DEFAULT_URL.into() } else { url },
            portmap: portmap.unwrap_or(IDENTITY_PORTMAP),
            portmap_measured: portmap.is_some(),
            decim,
            autostart,
            supply,
            pktms,
            wifips,
        }
    }

    pub fn set(&self, k: Key, v: &Value) -> Result<(), String> {
        let nvs = self.nvs.lock().unwrap();
        let r = match v {
            Value::Text(t) => nvs.set_str(k.nvs(), t),
            Value::Portmap(m) => nvs.set_blob(k.nvs(), m),
            Value::Decim(d) => nvs.set_u8(k.nvs(), *d),
            Value::Bool(b) => nvs.set_u8(k.nvs(), *b as u8),
            Value::Supply(m) => nvs.set_u8(k.nvs(), m.to_u8()),
            Value::Pktms(ms) => nvs.set_u8(k.nvs(), *ms),
            Value::Wifips(v) => nvs.set_u8(k.nvs(), *v),
        };
        r.map_err(|e| format!("NVS write failed: {e}"))
    }

    pub fn clear(&self, k: Key) -> Result<(), String> {
        self.nvs.lock().unwrap().remove(k.nvs()).map(|_| ()).map_err(|e| format!("NVS: {e}"))
    }

    pub fn erase(&self) -> Result<(), String> {
        for k in [Key::Ssid, Key::Pass, Key::Token, Key::Url, Key::Portmap, Key::Decim, Key::Autostart, Key::Supply, Key::Pktms, Key::Wifips] {
            self.clear(k)?;
        }
        Ok(())
    }
}

pub fn print(c: &Config) {
    println!("PACAL CONFIG ssid={} pass={} token={}", if c.ssid.is_empty() { "(not set)" } else { &c.ssid }, mask(&c.pass), mask(&c.token));
    println!(
        "PACAL CONFIG url={} portmap={:?}{} rate={} Hz pktms={} wifips={} autostart={} supply={} (CC gate {}..{} mV)",
        c.url,
        c.portmap,
        if c.portmap_measured { "" } else { " (identity, UNMEASURED)" },
        48_000 / c.decim as u32,
        c.pktms,
        if c.wifips == 1 { "min" } else { "none" },
        c.autostart as u8,
        c.supply.name(),
        c.supply.cc_window_mv().0,
        c.supply.cc_window_mv().1
    );
}
