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
            _ => return Err(format!("unknown key '{s}' (ssid, pass, token, url, portmap, decim, autostart)")),
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Value {
    Text(String),
    Portmap([u8; 8]),
    Decim(u8),
    Bool(bool),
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
  clear <key>               remove a setting
  erase                     remove all settings
  start | stop              microphone power + streaming (also: short BOOT press)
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
            };
            Ok(Command::Set(key, value))
        }
        "" => Err(String::new()),
        _ => Err(format!("unknown command '{word}' (try help)")),
    }
}

/// Mask a secret for display: length and last 4 characters only.
pub fn mask(s: &str) -> String {
    if s.is_empty() {
        return "(not set)".into();
    }
    let tail: String = s.chars().rev().take(4).collect::<Vec<_>>().into_iter().rev().collect();
    format!("({} chars, ...{tail})", s.chars().count())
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
        assert!(parse("frobnicate").is_err());
    }
    #[test]
    fn masks_and_lines() {
        assert_eq!(mask("pacal_secretvalue1234"), "(21 chars, ...1234)");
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
