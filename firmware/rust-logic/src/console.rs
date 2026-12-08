//! Line commands on the USB Serial/JTAG console. Secrets (Wi-Fi password,
//! upload token) are only ever written to NVS; `show` masks them.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Key {
    Ssid,
    Pass,
    Token,
    Url,
    Portmap,
    Decim,
    Autostart,
    Supply,
    Pktms,
    Wifips,
}

impl Key {
    pub fn nvs(&self) -> &'static str {
        match self {
            Key::Ssid => "ssid",
            Key::Pass => "pass",
            Key::Token => "token",
            Key::Url => "url",
            Key::Portmap => "portmap",
            Key::Decim => "decim",
            Key::Autostart => "autostart",
            Key::Supply => "supply",
            Key::Pktms => "pktms",
            Key::Wifips => "wifips",
        }
    }
    fn parse(s: &str) -> Result<Self, String> {
        Ok(match s {
            "ssid" => Key::Ssid,
            "pass" | "password" => Key::Pass,
            "token" => Key::Token,
            "url" => Key::Url,
            "portmap" => Key::Portmap,
            "decim" => Key::Decim,
            "autostart" => Key::Autostart,
            "supply" => Key::Supply,
            "pktms" => Key::Pktms,
            "wifips" => Key::Wifips,
            _ => return Err(format!("unknown key {} (ssid, pass, token, url, portmap, decim, autostart, supply, pktms, wifips)", echo(s))),
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Value {
    Text(String),
    Portmap([u8; 8]),
    Decim(u8),
    Bool(bool),
    Supply(Supply),
    Pktms(u8),
    /// Wi-Fi power save: 0 = none (default), 1 = min modem sleep.
    Wifips(u8),
}

/// Rice coder selection (console `encoder`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum EncoderMode {
    /// The device's fast coder on the capture core.
    #[default]
    Fast,
    /// Fast coder, channels 4..7 on the other core.
    Dual,
    /// pacal-proto's reference coder (same bytes, slower).
    Reference,
}

impl EncoderMode {
    pub fn name(self) -> &'static str {
        match self {
            EncoderMode::Fast => "fast",
            EncoderMode::Dual => "dual",
            EncoderMode::Reference => "ref",
        }
    }
    pub fn from_u8(v: u8) -> Self {
        match v {
            1 => EncoderMode::Dual,
            2 => EncoderMode::Reference,
            _ => EncoderMode::Fast,
        }
    }
    pub fn to_u8(self) -> u8 {
        match self {
            EncoderMode::Fast => 0,
            EncoderMode::Dual => 1,
            EncoderMode::Reference => 2,
        }
    }
}

/// Which USB sources the CC supply gate accepts. The sense pin reads about
/// 0.51 x the voltage on the connected CC pin (CC1/CC2 averaged through
/// 100 k each).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Supply {
    /// USB-C sources advertising 1.5 A or 3 A (sense ~0.44..0.86 V). Default.
    #[default]
    UsbC,
    /// Also default-USB sources such as a USB-A port with an A-to-C cable
    /// (Rp 56 k: V_CC ~0.25..0.61 V, sense ~0.13..0.31 V; a Pi port reads
    /// ~0.19 V). 150 mV stays above an unattached CC (sense under ~0.1 V).
    UsbDefault,
}

impl Supply {
    pub fn name(self) -> &'static str {
        match self {
            Supply::UsbC => "usbc",
            Supply::UsbDefault => "usb-default",
        }
    }
    /// CC sense window (mV, inclusive) for the supply gate and the
    /// in-capture re-check.
    pub fn cc_window_mv(self) -> (i32, i32) {
        match self {
            Supply::UsbC => (380, 1000),
            Supply::UsbDefault => (150, 1000),
        }
    }
    /// NVS encoding (u8).
    pub fn to_u8(self) -> u8 {
        self as u8
    }
    pub fn from_u8(v: u8) -> Self {
        if v == 1 {
            Supply::UsbDefault
        } else {
            Supply::UsbC
        }
    }
    pub fn parse(s: &str) -> Result<Self, String> {
        match s.trim() {
            "usbc" | "usb-c" => Ok(Supply::UsbC),
            "usb-default" | "usbdefault" => Ok(Supply::UsbDefault),
            _ => Err("supply must be usbc or usb-default".into()),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Command {
    Help,
    Show,
    Status,
    Start,
    Stop,
    Reboot,
    Erase,
    Scan,
    /// Stop capture, then reboot into the ROM serial download mode (esptool).
    Bootloader,
    /// Print the BMP388 temperature and pressure.
    Env,
    /// Test hook (RAM only): replace the captured audio with uniform noise
    /// of this peak amplitude (None: off), for worst-case CPU/radio load.
    Test(Option<u16>),
    /// Rice coder for new packets (RAM only).
    Encoder(EncoderMode),
    /// Encoder/halfband micro-benchmark on the device.
    Bench,
    Set(Key, Value),
    Clear(Key),
}

pub const HELP: &str = "commands:
  show                      configuration (secrets masked) and status
  status                    one-line stream status
  set ssid <name>           Wi-Fi network (rest of line, spaces allowed)
  set pass <password>       Wi-Fi password (empty for an open network: clear pass)
  set token <token>         upload token from the calibration web app (Device tokens)
  set url <https://...>     upload URL (default https://phasedarray-cal.east.colewinstanley.com/api/ingest)
  set portmap 0,1,...,7     DMA slot of ports 1A,1B,2A,2B,3A,3B,4A,4B (measured; default identity)
  set decim 2|1             2 = 24 kHz stream (default), 1 = 48 kHz
  set autostart 0|1         start streaming at boot (default 0)
  set pktms 20|50|100        packet length in ms (default 20; shorter = lower latency); reboot to apply
  set wifips none|min        Wi-Fi modem sleep: none (default, lowest latency) or min; reboot to apply
  set supply usbc|usb-default  CC supply gate: usbc = USB-C 1.5/3 A sources, 380..1000 mV (default);
                            usb-default = also USB-A/default-USB ports, 150..1000 mV (applies at the next start)
  clear <key>               remove a setting
  erase                     remove all settings
  start | stop              microphone power + streaming (also: short BOOT press)
  scan                      list Wi-Fi networks in range (SSID, channel, RSSI, security)
  bootloader                stop, mic power off, reboot into ROM download mode (esptool over UART0 or USB)
  env                       onboard BMP388: temperature (board, reads above room air), pressure
  test noise <peak> | off   TEST: replace the mic audio with loud noise (worst-case load; not saved)
  encoder fast|dual|ref     Rice coder: fast (core 1), dual (channels 4-7 on core 0), ref (pacal-proto); same bytes; not saved
  bench                     encoder / halfband timing on this device
  reboot                    restart (needed after changing ssid/pass)";

/// Parse a DMA permutation "a,b,c,d,e,f,g,h" (must be a permutation of 0..7).
pub fn parse_portmap(s: &str) -> Result<[u8; 8], String> {
    let parts: Vec<&str> = s.split(|c| c == ',' || c == ' ').filter(|p| !p.is_empty()).collect();
    if parts.len() != 8 {
        return Err("portmap needs 8 slot numbers".into());
    }
    let mut m = [0u8; 8];
    let mut seen = 0u8;
    for (i, p) in parts.iter().enumerate() {
        let v: u8 = p.parse().map_err(|_| format!("'{p}' is not a number"))?;
        if v > 7 || seen & (1 << v) != 0 {
            return Err("portmap must be a permutation of 0..7".into());
        }
        seen |= 1 << v;
        m[i] = v;
    }
    Ok(m)
}

pub fn parse(line: &str) -> Result<Command, String> {
    let line = line.trim_end_matches(['\r', '\n']);
    let trimmed = line.trim_start();
    let (word, rest) = match trimmed.find(' ') {
        Some(i) => (&trimmed[..i], &trimmed[i + 1..]),
        None => (trimmed, ""),
    };
    match word {
        "help" | "?" => Ok(Command::Help),
        "show" => Ok(Command::Show),
        "status" => Ok(Command::Status),
        "start" => Ok(Command::Start),
        "stop" => Ok(Command::Stop),
        "reboot" => Ok(Command::Reboot),
        "erase" => Ok(Command::Erase),
        "scan" => Ok(Command::Scan),
        "bootloader" => Ok(Command::Bootloader),
        "env" => Ok(Command::Env),
        "bench" => Ok(Command::Bench),
        "encoder" => match rest.trim() {
            "fast" => Ok(Command::Encoder(EncoderMode::Fast)),
            "ref" | "reference" => Ok(Command::Encoder(EncoderMode::Reference)),
            "dual" => Ok(Command::Encoder(EncoderMode::Dual)),
            _ => Err("encoder fast|dual|ref".into()),
        },
        "test" => {
            let mut it = rest.split_whitespace();
            match (it.next(), it.next()) {
                (Some("off"), None) => Ok(Command::Test(None)),
                (Some("noise"), Some(p)) => match p.parse::<u16>() {
                    Ok(p) if (1..=32767).contains(&p) => Ok(Command::Test(Some(p))),
                    _ => Err("test noise <peak 1..32767>".into()),
                },
                _ => Err("test noise <peak> | test off".into()),
            }
        }
        "clear" => Ok(Command::Clear(Key::parse(rest.trim())?)),
        "set" => {
            let rest = rest.trim_start();
            let (k, v) = match rest.find(' ') {
                Some(i) => (&rest[..i], &rest[i + 1..]),
                None => (rest, ""),
            };
            let key = Key::parse(k)?;
            let value = match key {
                Key::Ssid => {
                    if v.is_empty() || v.len() > 32 {
                        return Err("ssid must be 1..32 bytes".into());
                    }
                    Value::Text(v.to_string())
                }
                Key::Pass => {
                    if v.len() < 8 || v.len() > 64 {
                        return Err("WPA password must be 8..64 characters (use 'clear pass' for an open network)".into());
                    }
                    Value::Text(v.to_string())
                }
                Key::Token => {
                    let v = v.trim();
                    if v.len() < 20 || v.len() > 200 || !v.chars().all(|c| c.is_ascii_graphic()) {
                        return Err("token looks wrong (copy it exactly from the web app)".into());
                    }
                    Value::Text(v.to_string())
                }
                Key::Url => {
                    let v = v.trim();
                    if !(v.starts_with("https://") || v.starts_with("http://")) || v.len() > 200 {
                        return Err("url must start with https://".into());
                    }
                    Value::Text(v.to_string())
                }
                Key::Portmap => Value::Portmap(parse_portmap(v)?),
                Key::Decim => match v.trim() {
                    "1" => Value::Decim(1),
                    "2" => Value::Decim(2),
                    _ => return Err("decim must be 1 or 2".into()),
                },
                Key::Autostart => match v.trim() {
                    "0" | "off" | "no" => Value::Bool(false),
                    "1" | "on" | "yes" => Value::Bool(true),
                    _ => return Err("autostart must be 0 or 1".into()),
                },
                Key::Supply => Value::Supply(Supply::parse(v)?),
                Key::Wifips => match v.trim() {
                    "none" | "off" => Value::Wifips(0),
                    "min" => Value::Wifips(1),
                    _ => return Err("wifips must be none or min".into()),
                },
                Key::Pktms => match v.trim() {
                    "20" => Value::Pktms(20),
                    "50" => Value::Pktms(50),
                    "100" => Value::Pktms(100),
                    _ => return Err("pktms must be 20, 50 or 100".into()),
                },
            };
            Ok(Command::Set(key, value))
        }
        "" => Err(String::new()),
        _ => Err(format!("unknown command {} (try help)", echo(word))),
    }
}

/// Quote an unrecognised word in an error message only if it looks like a
/// mistyped command; anything else (e.g. a pasted password or token) is not
/// echoed, since console output is logged on probe hosts.
fn echo(word: &str) -> String {
    if !word.is_empty() && word.len() <= 12 && word.chars().all(|c| c.is_ascii_lowercase()) {
        format!("'{word}'")
    } else {
        "(not echoed)".into()
    }
}

/// Mask a secret for display: whether it is set and its length, nothing of
/// its content (console output ends up in logs on probe hosts).
pub fn mask(s: &str) -> String {
    if s.is_empty() {
        return "(not set)".into();
    }
    format!("(set, {} chars)", s.chars().count())
}

/// Accumulates console bytes into lines (max 255 chars; longer lines are
/// rejected as a whole).
#[derive(Default)]
pub struct LineBuffer {
    buf: Vec<u8>,
    overflow: bool,
}

impl LineBuffer {
    /// Feed bytes; returns completed lines (Err for an over-long line).
    pub fn feed(&mut self, bytes: &[u8]) -> Vec<Result<String, String>> {
        let mut out = Vec::new();
        for &b in bytes {
            if b == b'\r' || b == b'\n' {
                if self.overflow {
                    out.push(Err("line too long".into()));
                } else if !self.buf.is_empty() {
                    out.push(Ok(String::from_utf8_lossy(&self.buf).into_owned()));
                }
                self.buf.clear();
                self.overflow = false;
            } else if b == 8 || b == 127 {
                self.buf.pop();
            } else if self.buf.len() < 255 {
                self.buf.push(b);
            } else {
                self.overflow = true;
            }
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn parses_commands() {
        assert_eq!(parse("set ssid My Home WiFi").unwrap(), Command::Set(Key::Ssid, Value::Text("My Home WiFi".into())));
        assert_eq!(parse("set pass correct horse battery").unwrap(), Command::Set(Key::Pass, Value::Text("correct horse battery".into())));
        assert!(parse("set pass short").is_err());
        assert!(matches!(parse("set token pacal_abcdefghijklmnopqrstuvwxyz0123").unwrap(), Command::Set(Key::Token, _)));
        assert!(parse("set token abc").is_err());
        assert!(parse("set url ftp://x").is_err());
        assert_eq!(parse("set portmap 1,0,3,2,5,4,7,6").unwrap(), Command::Set(Key::Portmap, Value::Portmap([1, 0, 3, 2, 5, 4, 7, 6])));
        assert!(parse("set portmap 0,0,1,2,3,4,5,6").is_err());
        assert!(parse("set portmap 0,1,2").is_err());
        assert_eq!(parse("set decim 1").unwrap(), Command::Set(Key::Decim, Value::Decim(1)));
        assert_eq!(parse("clear token").unwrap(), Command::Clear(Key::Token));
        assert_eq!(parse("start\r").unwrap(), Command::Start);
        assert_eq!(parse("scan").unwrap(), Command::Scan);
        assert!(HELP.contains("scan"));
        assert_eq!(parse("bootloader").unwrap(), Command::Bootloader);
        assert_eq!(parse("env").unwrap(), Command::Env);
        assert_eq!(parse("test noise 12000").unwrap(), Command::Test(Some(12000)));
        assert_eq!(parse("test off").unwrap(), Command::Test(None));
        assert!(parse("test noise 0").is_err());
        assert!(parse("test noise 40000").is_err());
        assert_eq!(parse("encoder ref").unwrap(), Command::Encoder(EncoderMode::Reference));
        assert_eq!(parse("encoder fast").unwrap(), Command::Encoder(EncoderMode::Fast));
        assert_eq!(parse("encoder dual").unwrap(), Command::Encoder(EncoderMode::Dual));
        assert_eq!(parse("bench").unwrap(), Command::Bench);
        assert!(HELP.contains("env "));
        assert_eq!(parse("set supply usb-default").unwrap(), Command::Set(Key::Supply, Value::Supply(Supply::UsbDefault)));
        assert_eq!(parse("set supply usbc").unwrap(), Command::Set(Key::Supply, Value::Supply(Supply::UsbC)));
        assert!(parse("set supply 5V").is_err());
        assert_eq!(parse("set pktms 20").unwrap(), Command::Set(Key::Pktms, Value::Pktms(20)));
        assert_eq!(parse("set pktms 100").unwrap(), Command::Set(Key::Pktms, Value::Pktms(100)));
        assert!(parse("set pktms 30").is_err());
        assert_eq!(parse("set wifips none").unwrap(), Command::Set(Key::Wifips, Value::Wifips(0)));
        assert_eq!(parse("set wifips min").unwrap(), Command::Set(Key::Wifips, Value::Wifips(1)));
        assert!(parse("set wifips max").is_err());
        assert!(HELP.contains("set wifips"));
        assert!(HELP.contains("set pktms"));
        assert!(HELP.contains("set supply"));
        assert_eq!(Supply::default(), Supply::UsbC);
        assert_eq!(Supply::UsbC.cc_window_mv(), (380, 1000));
        assert_eq!(Supply::UsbDefault.cc_window_mv(), (150, 1000));
        for m in [Supply::UsbC, Supply::UsbDefault] {
            assert_eq!(Supply::from_u8(m.to_u8()), m);
        }
        // Unknown stored values fall back to the strict default.
        assert_eq!(Supply::from_u8(7), Supply::UsbC);
        assert!(HELP.contains("bootloader"));
        // Typos are echoed; anything that could be a pasted secret is not.
        assert!(parse("stat").unwrap_err().contains("'stat'"));
        let e = parse("pacal_Xk3secretTOKENvalue99").unwrap_err();
        assert!(!e.contains("Xk3secret"), "{e}");
        let e = parse("set hunter2hunter2 x").unwrap_err();
        assert!(!e.contains("hunter2"), "{e}");
        let e = parse("set pass short").unwrap_err();
        assert!(!e.contains("short"), "{e}");
        assert!(parse("frobnicate").is_err());
    }
    #[test]
    fn masks_and_lines() {
        assert_eq!(mask("pacal_secretvalue1234"), "(set, 21 chars)");
        assert!(!mask("pacal_secretvalue1234").contains("1234"));
        assert_eq!(mask(""), "(not set)");
        let mut lb = LineBuffer::default();
        let mut v = lb.feed(b"sho");
        assert!(v.is_empty());
        v = lb.feed(b"w\r\nstat\x08tus\n");
        assert_eq!(v, vec![Ok("show".to_string()), Ok("status".to_string())]);
        let long = vec![b'a'; 400];
        let v = lb.feed(&long);
        assert!(v.is_empty());
        assert!(lb.feed(b"\n")[0].is_err());
    }
}
