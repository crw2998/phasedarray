//! Device diagnostics for the web app.
//!
//! Two sources, shown side by side on the phone:
//! * the server's own view of the uplink: posts accepted / rejected (with the
//!   last rejection's error text), capture restarts per minute, reboots;
//! * the device's telemetry reports (`POST /api/ingest/status`, JSON, every
//!   ~2 s even while not streaming): supply (USB CC mV), capture state and
//!   stop reason, ring / uplink counters, Wi-Fi, memory, timing, and its
//!   recent ERROR/WARN log lines.
//!
//! Telemetry is free-form JSON: unknown keys are kept and shown generically,
//! so firmware can add fields without a server change. The `log` array is
//! moved into a server-side ring, de-duplicated on (boot_id, seq).

use serde::Serialize;
use serde_json::{Map, Value};
use std::collections::VecDeque;

/// Log lines kept in memory / sent to the phone with each device status.
const LOG_KEEP: usize = 200;
const LOG_SEND: usize = 30;
/// Longest log message / rejection text kept (chars).
const MSG_MAX: usize = 300;
const REJECT_MAX: usize = 600;
/// Telemetry bodies above this are refused (the route also caps the body).
pub const TELEMETRY_MAX_BYTES: usize = 16 * 1024;
/// A device that has not reported for this long is shown as not reporting.
const TELEMETRY_STALE_MS: f64 = 6000.0;
/// Window for the "capture restarts per minute" rate.
const EPOCH_WINDOW_US: f64 = 60e6;
/// The same rejection text is logged again at most this often.
const REJECT_RELOG_US: f64 = 30e6;

#[derive(Serialize, Clone, Debug, PartialEq)]
pub struct LogLine {
    /// Server receive time (µs since the Unix epoch).
    pub rx_us: f64,
    /// "device" or "server".
    pub src: &'static str,
    /// "error", "warn" or "info".
    pub level: String,
    pub msg: String,
    /// Device uptime when it logged the line, if it said.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub dev_ms: Option<u64>,
}

#[derive(Default)]
pub struct Diag {
    pub posts_ok: u64,
    pub packets_ok: u64,
    pub posts_rejected: u64,
    pub last_post_us: f64,
    last_reject: Option<(f64, String)>,
    last_reject_logged: Option<(f64, String)>,
    epoch_starts: VecDeque<f64>,
    epochs_total: u64,
    telemetry: Option<(f64, Value)>,
    pub telemetry_posts: u64,
    /// Last device boot seen (from packets or telemetry) and the highest log
    /// seq taken from it.
    boot: Option<u64>,
    max_seq: Option<u64>,
    log: VecDeque<LogLine>,
    audio_online: bool,
}

fn clip(s: &str, n: usize) -> String {
    if s.chars().count() <= n {
        s.to_string()
    } else {
        let mut t: String = s.chars().take(n).collect();
        t.push('…');
        t
    }
}

fn level_of(v: Option<&Value>) -> String {
    match v.and_then(Value::as_str).map(str::to_ascii_lowercase).as_deref() {
        Some("error" | "err" | "e") => "error".into(),
        Some("warn" | "warning" | "w") => "warn".into(),
        _ => "info".into(),
    }
}

impl Diag {
    fn push_log(&mut self, line: LogLine) {
        if self.log.len() == LOG_KEEP {
            self.log.pop_front();
        }
        self.log.push_back(line);
    }

    pub fn server_log(&mut self, now_us: f64, level: &str, msg: &str) {
        self.push_log(LogLine { rx_us: now_us, src: "server", level: level.into(), msg: clip(msg, MSG_MAX), dev_ms: None });
    }

    /// A device boot id was seen (packet header or telemetry). Logs reboots.
    fn note_boot(&mut self, now_us: f64, boot_id: u64) {
        if self.boot != Some(boot_id) {
            if let Some(prev) = self.boot {
                self.server_log(now_us, "warn", &format!("device rebooted (boot {prev:08x} -> {boot_id:08x})"));
            }
            self.boot = Some(boot_id);
            self.max_seq = None;
        }
    }

    /// Called about once a second: logs audio stream stop / resume.
    pub fn note_audio(&mut self, now_us: f64, online: bool) {
        if online != self.audio_online {
            self.audio_online = online;
            if online {
                self.server_log(now_us, "info", "audio stream started");
            } else {
                self.server_log(now_us, "warn", "no audio from the device for 5 s");
            }
        }
    }

    pub fn post_ok(&mut self, now_us: f64, packets: usize) {
        self.posts_ok += 1;
        self.packets_ok += packets as u64;
        self.last_post_us = now_us;
    }

    /// An upload the server could not parse. Logged to the ring when the text
    /// changes, or every 30 s while it repeats (a device retrying a batch).
    pub fn post_rejected(&mut self, now_us: f64, error: &str) {
        self.posts_rejected += 1;
        self.last_post_us = now_us;
        let e = clip(error, REJECT_MAX);
        let relog = match &self.last_reject_logged {
            Some((t, prev)) => *prev != e || now_us - t >= REJECT_RELOG_US,
            None => true,
        };
        if relog {
            self.server_log(now_us, "error", &format!("upload rejected (HTTP 400): {e}"));
            self.last_reject_logged = Some((now_us, e.clone()));
        }
        self.last_reject = Some((now_us, e));
    }

    /// A packet started a new capture epoch (or a new boot).
    pub fn epoch_started(&mut self, now_us: f64, boot_id: u32, _epoch: u32) {
        self.note_boot(now_us, boot_id as u64);
        self.epochs_total += 1;
        self.epoch_starts.push_back(now_us);
        while self.epoch_starts.front().is_some_and(|t| now_us - t > EPOCH_WINDOW_US) {
            self.epoch_starts.pop_front();
        }
    }

    /// A device telemetry report. Must be a JSON object; its `log` array goes
    /// to the ring, everything else is kept as the latest report.
    pub fn telemetry(&mut self, now_us: f64, v: Value) -> Result<(), String> {
        let Value::Object(mut obj) = v else { return Err("telemetry must be a JSON object".into()) };
        if let Some(b) = obj.get("boot_id").and_then(Value::as_u64) {
            self.note_boot(now_us, b);
        }
        if let Some(Value::Array(lines)) = obj.remove("log") {
            // Oldest first, so seq order is preserved in the ring.
            let mut lines: Vec<Map<String, Value>> = lines.into_iter().filter_map(|l| if let Value::Object(m) = l { Some(m) } else { None }).collect();
            lines.sort_by_key(|m| m.get("seq").and_then(Value::as_u64).unwrap_or(0));
            for m in lines {
                let msg = m.get("msg").and_then(Value::as_str).unwrap_or("").trim().to_string();
                if msg.is_empty() {
                    continue;
                }
                let dev_ms = m.get("ms").and_then(Value::as_u64);
                match m.get("seq").and_then(Value::as_u64) {
                    Some(seq) => {
                        if self.max_seq.is_some_and(|mx| seq <= mx) {
                            continue;
                        }
                        self.max_seq = Some(seq);
                    }
                    // No seq: skip exact repeats of a recent device line.
                    None => {
                        let m2 = clip(&msg, MSG_MAX);
                        if self.log.iter().rev().take(32).any(|l| l.src == "device" && l.msg == m2 && l.dev_ms == dev_ms) {
                            continue;
                        }
                    }
                }
                self.push_log(LogLine { rx_us: now_us, src: "device", level: level_of(m.get("level")), msg: clip(&msg, MSG_MAX), dev_ms });
            }
        }
        self.telemetry_posts += 1;
        self.telemetry = Some((now_us, Value::Object(obj)));
        Ok(())
    }

    /// JSON for the phone: `{server, telemetry, log}`; ages in ms.
    pub fn view(&self, now_us: f64) -> Value {
        let age = |t: f64| ((now_us - t) / 1000.0).max(0.0).round();
        let n = self.log.len();
        let log: Vec<Value> = self
            .log
            .iter()
            .skip(n.saturating_sub(LOG_SEND))
            .map(|l| {
                let mut o = serde_json::json!({"age_ms": age(l.rx_us), "src": l.src, "level": l.level, "msg": l.msg});
                if let Some(ms) = l.dev_ms {
                    o["dev_ms"] = ms.into();
                }
                o
            })
            .collect();
        serde_json::json!({
            "server": {
                "posts_ok": self.posts_ok,
                "packets_ok": self.packets_ok,
                "posts_rejected": self.posts_rejected,
                "last_post_age_ms": if self.last_post_us > 0.0 { Some(age(self.last_post_us)) } else { None },
                "last_reject": self.last_reject.as_ref().map(|(t, e)| serde_json::json!({"age_ms": age(*t), "error": e})),
                "epochs_last_min": self.epoch_starts.iter().filter(|t| now_us - **t <= EPOCH_WINDOW_US).count(),
                "epochs_total": self.epochs_total,
                "telemetry_posts": self.telemetry_posts,
            },
            "telemetry": self.telemetry.as_ref().map(|(t, v)| serde_json::json!({
                "age_ms": age(*t),
                "fresh": now_us - t < TELEMETRY_STALE_MS * 1000.0,
                "data": v,
            })),
            "log": log,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn telemetry_log_dedupes_by_seq_and_resets_on_reboot() {
        let mut d = Diag::default();
        let t0 = 1.0e15;
        let rep = |seqs: &[u64], boot: u64| {
            json!({
                "boot_id": boot, "run": false, "cc": {"lo_mv": 362, "hi_mv": 449, "ok": false},
                "log": seqs.iter().map(|s| json!({"seq": s, "ms": s * 1000, "level": "ERROR", "msg": format!("line {s}")})).collect::<Vec<_>>(),
            })
        };
        d.telemetry(t0, rep(&[1, 2, 3], 7)).unwrap();
        d.telemetry(t0 + 2e6, rep(&[2, 3, 4], 7)).unwrap();
        let v = d.view(t0 + 3e6);
        let msgs: Vec<_> = v["log"].as_array().unwrap().iter().map(|l| l["msg"].as_str().unwrap().to_string()).collect();
        assert_eq!(msgs, ["line 1", "line 2", "line 3", "line 4"]);
        assert_eq!(v["log"][0]["level"], "error");
        // The log array is not kept in the stored report.
        assert!(v["telemetry"]["data"].get("log").is_none());
        assert_eq!(v["telemetry"]["data"]["cc"]["lo_mv"], 362);
        assert_eq!(v["telemetry"]["fresh"], true);
        // Reboot: seq restarts; the server notes the reboot.
        d.telemetry(t0 + 4e6, rep(&[1], 9)).unwrap();
        let v = d.view(t0 + 10e6);
        let log = v["log"].as_array().unwrap();
        assert_eq!(log.len(), 6);
        assert_eq!(log[4]["src"], "server");
        assert!(log[4]["msg"].as_str().unwrap().contains("rebooted"));
        assert_eq!(log[5]["msg"], "line 1");
        assert_eq!(v["telemetry"]["fresh"], false);
        assert!(d.telemetry(t0, json!([1, 2])).is_err());
    }

    #[test]
    fn rejections_are_counted_and_logged_once_per_text() {
        let mut d = Diag::default();
        let t0 = 1.0e15;
        for i in 0..10 {
            d.post_rejected(t0 + i as f64 * 5e6, "packet at byte 21810: packet: Codec(Overflow)");
        }
        d.post_ok(t0 + 51e6, 16);
        let v = d.view(t0 + 52e6);
        assert_eq!(v["server"]["posts_rejected"], 10);
        assert_eq!(v["server"]["posts_ok"], 1);
        assert_eq!(v["server"]["packets_ok"], 16);
        // Logged at 0 s and again at 30 s (same text), not 10 times.
        assert_eq!(v["log"].as_array().unwrap().len(), 2);
        assert!(v["server"]["last_reject"]["error"].as_str().unwrap().contains("Codec(Overflow)"));
        assert_eq!(v["server"]["last_post_age_ms"], 1000.0);
    }

    #[test]
    fn epoch_rate_window() {
        let mut d = Diag::default();
        let t0 = 1.0e15;
        for i in 0..200 {
            d.epoch_started(t0 + i as f64 * 0.35e6, 0x7de0c11b, i);
        }
        let now = t0 + 199.0 * 0.35e6;
        let v = d.view(now);
        assert_eq!(v["server"]["epochs_total"], 200);
        let n = v["server"]["epochs_last_min"].as_u64().unwrap();
        assert!((170..=173).contains(&n), "{n}");
        // Log lines never exceed LOG_SEND in a view.
        for i in 0..100 {
            d.server_log(now, "info", &format!("x{i}"));
        }
        assert_eq!(d.view(now)["log"].as_array().unwrap().len(), LOG_SEND);
    }
}
