//! Device telemetry for the web app (`POST {base}/api/ingest/status`): the
//! recent-events log ring and a minimal JSON object writer. The firmware
//! fills the object from its status counters; secrets (token, Wi-Fi password,
//! SSID) are never written.

use std::collections::VecDeque;
use std::fmt::{Display, Write};

/// Entries kept (and sent with every status post; the server dedupes on
/// `(boot_id, seq)`).
pub const LOG_ENTRIES: usize = 16;
/// Longest message kept, in bytes (keeps the body well under 8 kB).
pub const MSG_MAX: usize = 200;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Level {
    Error,
    Warn,
    Info,
}

impl Level {
    pub fn as_str(self) -> &'static str {
        match self {
            Level::Error => "error",
            Level::Warn => "warn",
            Level::Info => "info",
        }
    }
}

#[derive(Clone, Debug)]
pub struct LogEntry {
    pub seq: u32,
    pub ms: u64,
    pub level: Level,
    pub msg: String,
}

/// The last [`LOG_ENTRIES`] events; `seq` increases by one per event from 1.
pub struct LogRing {
    next_seq: u32,
    entries: VecDeque<LogEntry>,
}

impl Default for LogRing {
    fn default() -> Self {
        Self::new()
    }
}

impl LogRing {
    pub const fn new() -> Self {
        Self { next_seq: 1, entries: VecDeque::new() }
    }

    pub fn push(&mut self, ms: u64, level: Level, msg: &str) {
        let mut end = msg.len().min(MSG_MAX);
        while !msg.is_char_boundary(end) {
            end -= 1;
        }
        if self.entries.len() == LOG_ENTRIES {
            self.entries.pop_front();
        }
        self.entries.push_back(LogEntry { seq: self.next_seq, ms, level, msg: msg[..end].to_string() });
        self.next_seq += 1;
    }

    pub fn entries(&self) -> impl Iterator<Item = &LogEntry> {
        self.entries.iter()
    }
}

/// Append `s` as a JSON string literal (with quotes).
pub fn escape(s: &str, out: &mut String) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

/// Minimal JSON writer: nested objects and arrays, keys escaped, commas
/// handled. Numbers are written with `Display` (pass integers or finite
/// floats only).
pub struct Json {
    out: String,
    /// Per open container: has it got an element yet?
    nonempty: Vec<bool>,
}

impl Default for Json {
    fn default() -> Self {
        Self::new()
    }
}

impl Json {
    pub fn new() -> Self {
        Self { out: String::from("{"), nonempty: vec![false] }
    }

    fn sep(&mut self, key: Option<&str>) {
        if let Some(n) = self.nonempty.last_mut() {
            if *n {
                self.out.push(',');
            }
            *n = true;
        }
        if let Some(k) = key {
            escape(k, &mut self.out);
            self.out.push(':');
        }
    }

    pub fn num(&mut self, k: &str, v: impl Display) -> &mut Self {
        self.sep(Some(k));
        let _ = write!(self.out, "{v}");
        self
    }
    pub fn null(&mut self, k: &str) -> &mut Self {
        self.sep(Some(k));
        self.out.push_str("null");
        self
    }
    /// A finite float with `decimals` places; `null` for NaN/infinity.
    pub fn float(&mut self, k: &str, v: f64, decimals: usize) -> &mut Self {
        if !v.is_finite() {
            return self.null(k);
        }
        self.sep(Some(k));
        let _ = write!(self.out, "{v:.decimals$}");
        self
    }
    pub fn bool(&mut self, k: &str, v: bool) -> &mut Self {
        self.sep(Some(k));
        self.out.push_str(if v { "true" } else { "false" });
        self
    }
    pub fn str(&mut self, k: &str, v: &str) -> &mut Self {
        self.sep(Some(k));
        escape(v, &mut self.out);
        self
    }
    /// `[a,b,...]` of numbers.
    pub fn nums(&mut self, k: &str, v: &[i64]) -> &mut Self {
        self.sep(Some(k));
        self.out.push('[');
        for (i, x) in v.iter().enumerate() {
            if i > 0 {
                self.out.push(',');
            }
            let _ = write!(self.out, "{x}");
        }
        self.out.push(']');
        self
    }
    /// Open an object: under key `k`, or as an array element when `k` is None.
    pub fn obj(&mut self, k: Option<&str>) -> &mut Self {
        self.sep(k);
        self.out.push('{');
        self.nonempty.push(false);
        self
    }
    pub fn arr(&mut self, k: &str) -> &mut Self {
        self.sep(Some(k));
        self.out.push('[');
        self.nonempty.push(false);
        self
    }
    pub fn end_obj(&mut self) -> &mut Self {
        self.nonempty.pop();
        self.out.push('}');
        self
    }
    pub fn end_arr(&mut self) -> &mut Self {
        self.nonempty.pop();
        self.out.push(']');
        self
    }
    /// Close the top-level object and return the text.
    pub fn finish(mut self) -> String {
        while self.nonempty.len() > 1 {
            self.nonempty.pop();
            self.out.push('}');
        }
        self.out.push('}');
        self.out
    }

    /// The `log` array from a ring.
    pub fn log(&mut self, ring: &LogRing) -> &mut Self {
        self.arr("log");
        for e in ring.entries() {
            self.obj(None).num("seq", e.seq).num("ms", e.ms).str("level", e.level.as_str()).str("msg", &e.msg).end_obj();
        }
        self.end_arr()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ring_keeps_last_entries_with_increasing_seq() {
        let mut r = LogRing::new();
        for i in 0..40u64 {
            r.push(i * 10, if i % 3 == 0 { Level::Error } else { Level::Info }, &format!("event {i}"));
        }
        let v: Vec<_> = r.entries().collect();
        assert_eq!(v.len(), LOG_ENTRIES);
        assert_eq!(v[0].seq, 25);
        assert_eq!(v.last().unwrap().seq, 40);
        assert_eq!(v.last().unwrap().msg, "event 39");
        // Truncation at a char boundary.
        r.push(0, Level::Warn, &"é".repeat(150));
        let last = r.entries().last().unwrap();
        assert!(last.msg.len() <= MSG_MAX && last.msg.chars().all(|c| c == 'é'));
    }

    #[test]
    fn json_is_valid_and_small() {
        let mut r = LogRing::new();
        for i in 0..LOG_ENTRIES {
            // Worst case: maximum length, quotes, backslashes, control chars.
            let m = format!("capture stopped (cause=\"dma\\overflow\")\n\t\u{1}{}", "x".repeat(300 + i));
            r.push(1000 + i as u64, Level::Warn, &m);
        }
        let mut j = Json::new();
        j.str("fw", "0.2.0+a123f24-dirty").num("boot_id", 0xb059d33du32).num("uptime_ms", 123_456u64).bool("run", false);
        j.obj(Some("wifi")).bool("connected", true).num("rssi", -48).num("channel", 1).str("auth", "WPA3-SAE").end_obj();
        j.obj(Some("cc")).num("lo_mv", 435).num("hi_mv", 452).bool("ok", true).str("phase", "idle").num("age_ms", 800).end_obj();
        j.nums("cc_window_mv", &[380, 1000]);
        j.obj(Some("timing")).num("read_gap_max_us", 2702).end_obj();
        j.log(&r);
        let s = j.finish();
        assert!(s.len() < 8 * 1024, "{} bytes", s.len());
        let v: serde_json::Value = serde_json::from_str(&s).unwrap_or_else(|e| panic!("{e}: {s}"));
        assert_eq!(v["boot_id"], 0xb059d33du32);
        assert_eq!(v["wifi"]["rssi"], -48);
        assert_eq!(v["cc_window_mv"][1], 1000);
        assert_eq!(v["log"].as_array().unwrap().len(), LOG_ENTRIES);
        assert_eq!(v["log"][0]["level"], "warn");
        assert!(v["log"][0]["msg"].as_str().unwrap().starts_with("capture stopped (cause=\"dma\\overflow\")\n\t\u{1}"));
        // Empty containers and a lone object.
        let mut j = Json::new();
        j.arr("log").end_arr().obj(Some("timing")).end_obj();
        assert_eq!(j.finish(), "{\"log\":[],\"timing\":{}}");
        // null and floats (non-finite -> null).
        let mut j = Json::new();
        j.null("env").float("t", 23.456, 2).float("bad", f64::NAN, 2).float("p", 101325.04, 1);
        let s = j.finish();
        assert_eq!(s, "{\"env\":null,\"t\":23.46,\"bad\":null,\"p\":101325.0}");
        assert!(serde_json::from_str::<serde_json::Value>(&s).is_ok());
    }
}
