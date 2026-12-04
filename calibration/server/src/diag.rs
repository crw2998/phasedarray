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
//!
//! Latency (`latency` in the view): packet age (server receive time minus the
//! device clock at each packet's last frame) over the last 10 s, detection
//! latency (call end at the array to the result being pushed) for calibration
//! calls and Returns probes, and the cadence of the fast `levels` push. The
//! uplink transport (WebSocket `/api/ingest/ws` or HTTPS POST) and the
//! WebSocket's counters are under `server`.

use crate::latency::{Rolling, Stats};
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

/// Latency statistics (see the module docs).
pub struct Latency {
    /// Packet age, ms, last 10 s; `age_synced`: from the device's SNTP clock
    /// (else relative to the fastest packet of the epoch).
    pub packet_age: Rolling,
    pub age_synced: bool,
    /// Calibration calls: call end -> `detection` pushed, and its compute part, ms.
    pub calls: Rolling,
    pub calls_compute: Rolling,
    /// Calls without an early result (first pushed from the wide window).
    pub calls_wide: u64,
    /// Returns probes: call end -> `probe_result` sent, and its compute part, ms.
    pub probes: Rolling,
    pub probes_compute: Rolling,
    /// `levels` pushes (value: interval since the previous one, ms).
    pub levels: Rolling,
    last_levels_us: f64,
    /// Last `latency:` log line (one every 30 s while audio flows).
    last_log_us: f64,
}

impl Default for Latency {
    fn default() -> Self {
        Self {
            packet_age: Rolling::new(10.0, 4000),
            age_synced: true,
            calls: Rolling::new(900.0, 200),
            calls_compute: Rolling::new(900.0, 200),
            calls_wide: 0,
            probes: Rolling::new(900.0, 100),
            probes_compute: Rolling::new(900.0, 100),
            levels: Rolling::new(5.0, 400),
            last_levels_us: 0.0,
            last_log_us: 0.0,
        }
    }
}

/// The device's WebSocket uplink as the server sees it.
#[derive(Default)]
pub struct WsUplink {
    /// Device WebSockets open now, and since when (the newest).
    pub open: u32,
    pub opened_us: f64,
    pub connects: u64,
    pub last_close: Option<(f64, String)>,
    pub frames: u64,
    pub packets: u64,
    pub bytes: u64,
    pub rejected: u64,
    pub acks: u64,
    pub cmd_pushes: u64,
    pub last_frame_us: f64,
}

#[derive(Default)]
pub struct Diag {
    pub posts_ok: u64,
    pub packets_ok: u64,
    pub posts_rejected: u64,
    pub last_post_us: f64,
    /// Packets already held (retries, resends after a reconnect) or from a
    /// finished capture epoch: ignored.
    pub dup_packets: u64,
    pub ws: WsUplink,
    pub lat: Latency,
    /// Calls whose final pass changed the early (provisional) result beyond its SNR.
    pub early_changed: u64,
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
    /// Remote command waiting for the device (id, name, queued at).
    command: Option<(u64, String, f64)>,
    /// Last command's outcome (id, name, outcome, at).
    command_outcome: Option<(u64, String, String, f64)>,
    last_command_id: u64,
}

/// Remote capture commands the web app may send (nothing else is reachable).
pub const COMMANDS: [&str; 2] = ["start", "stop"];
/// A command the device has not acknowledged by then is dropped.
pub const COMMAND_TTL_US: f64 = 30e6;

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

    /// Queue a remote start/stop for the device; it is delivered in the next
    /// telemetry response (firmware >= 0.2.5) and cleared by its `cmd_ack`.
    /// Ids are server wall-clock ms, monotonic across server restarts.
    pub fn queue_command(&mut self, now_us: f64, name: &str) -> Result<u64, String> {
        if !COMMANDS.contains(&name) {
            return Err(format!("unknown command '{}' (allowed: start, stop)", clip(name, 20)));
        }
        let id = ((now_us / 1000.0) as u64).max(self.last_command_id + 1);
        self.last_command_id = id;
        self.command = Some((id, name.to_string(), now_us));
        self.server_log(now_us, "info", &format!("remote {name} requested from the web app (id {id})"));
        Ok(id)
    }

    /// The command to hand to the device in this telemetry response, if any.
    pub fn pending_command(&mut self, now_us: f64) -> Option<(u64, String)> {
        self.expire_command(now_us);
        self.command.as_ref().map(|(id, name, _)| (*id, name.clone()))
    }

    fn expire_command(&mut self, now_us: f64) {
        if let Some((id, name, t)) = self.command.clone() {
            if now_us - t > COMMAND_TTL_US {
                self.server_log(now_us, "warn", &format!("remote {name} (id {id}) expired: the device did not pick it up within 30 s"));
                self.command_outcome = Some((id, name, "expired".into(), now_us));
                self.command = None;
            }
        }
    }

    /// Called about once a second: logs audio stream stop / resume and
    /// expires unacknowledged commands.
    pub fn note_audio(&mut self, now_us: f64, online: bool) {
        self.expire_command(now_us);
        if online && now_us - self.lat.last_log_us >= 30e6 {
            // Server-side record of the latency figures shown in Diagnostics.
            self.lat.last_log_us = now_us;
            let t = self.telemetry.as_ref().map(|(_, v)| v.clone()).unwrap_or_default();
            eprintln!(
                "latency: {} transport={} temp_c={}",
                self.latency_view(now_us),
                t.get("uplink_transport").and_then(Value::as_str).unwrap_or("?"),
                t.get("env").and_then(|e| e.get("temp_c")).map(|v| v.to_string()).unwrap_or_else(|| "-".into())
            );
        }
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
        self.note_reject(now_us, "upload rejected (HTTP 400)", error);
    }

    fn note_reject(&mut self, now_us: f64, what: &str, error: &str) {
        let e = clip(error, REJECT_MAX);
        let relog = match &self.last_reject_logged {
            Some((t, prev)) => *prev != e || now_us - t >= REJECT_RELOG_US,
            None => true,
        };
        if relog {
            self.server_log(now_us, "error", &format!("{what}: {e}"));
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
        if let Some(ack) = obj.get("cmd_ack").and_then(Value::as_u64) {
            self.command_acked(now_us, ack, obj.get("cmd_result").and_then(Value::as_str));
        }
        self.telemetry_posts += 1;
        self.telemetry = Some((now_us, Value::Object(obj)));
        Ok(())
    }

    /// The device ran command `ack` (or a later one) with this result:
    /// clears the pending command it covers.
    pub fn command_acked(&mut self, now_us: f64, ack: u64, result: Option<&str>) {
        if let Some((id, name, _)) = self.command.clone() {
            if ack >= id {
                let outcome = result.unwrap_or("ok").to_string();
                self.server_log(now_us, if outcome == "ok" { "info" } else { "warn" }, &format!("device ran remote {name} (id {id}): {}", clip(&outcome, 80)));
                self.command_outcome = Some((id, name, clip(&outcome, 80), now_us));
                self.command = None;
            }
        }
    }

    // ------------------------------------------------------- WebSocket uplink

    pub fn ws_opened(&mut self, now_us: f64, label: &str) {
        self.ws.open += 1;
        self.ws.connects += 1;
        self.ws.opened_us = now_us;
        self.server_log(now_us, "info", &format!("device '{}' connected over WebSocket", clip(label, 40)));
    }

    pub fn ws_closed(&mut self, now_us: f64, why: &str) {
        self.ws.open = self.ws.open.saturating_sub(1);
        self.ws.last_close = Some((now_us, clip(why, 120)));
        self.server_log(now_us, "warn", &format!("device WebSocket closed: {}", clip(why, 120)));
    }

    /// A binary frame (packets) arrived on the WebSocket.
    pub fn ws_frame(&mut self, now_us: f64, bytes: usize, packets: usize) {
        self.ws.frames += 1;
        self.ws.bytes += bytes as u64;
        self.ws.last_frame_us = now_us;
        self.ws.packets += packets as u64;
    }

    /// A WebSocket frame the server could not parse (answered with `reject`).
    pub fn ws_rejected(&mut self, now_us: f64, error: &str) {
        self.ws.rejected += 1;
        self.ws.last_frame_us = now_us;
        self.note_reject(now_us, "packet rejected (WebSocket)", error);
    }

    /// "ws" or "post": the transport that delivered audio most recently
    /// (within 5 s), else "ws" while a device WebSocket is open; None otherwise.
    pub fn transport(&self, now_us: f64) -> Option<&'static str> {
        let recent = |t: f64| t > 0.0 && now_us - t < 5e6;
        match (recent(self.ws.last_frame_us), recent(self.last_post_us)) {
            (true, false) => Some("ws"),
            (false, true) => Some("post"),
            (true, true) => Some(if self.ws.last_frame_us >= self.last_post_us { "ws" } else { "post" }),
            (false, false) if self.ws.open > 0 => Some("ws"),
            _ => None,
        }
    }

    // ------------------------------------------------------- latency

    pub fn packet_age(&mut self, now_us: f64, age_ms: f64, synced: bool) {
        if synced != self.lat.age_synced {
            // Absolute and relative ages do not mix.
            self.lat.packet_age = Rolling::new(10.0, 4000);
            self.lat.age_synced = synced;
        }
        self.lat.packet_age.push(now_us, age_ms);
    }

    pub fn call_latency(&mut self, now_us: f64, latency_ms: f64, compute_ms: f64, wide: bool) {
        self.lat.calls.push(now_us, latency_ms);
        self.lat.calls_compute.push(now_us, compute_ms);
        self.lat.calls_wide += wide as u64;
    }

    pub fn probe_latency(&mut self, now_us: f64, latency_ms: f64, compute_ms: f64) {
        self.lat.probes.push(now_us, latency_ms);
        self.lat.probes_compute.push(now_us, compute_ms);
    }

    pub fn levels_pushed(&mut self, now_us: f64) {
        if self.lat.last_levels_us > 0.0 {
            self.lat.levels.push(now_us, (now_us - self.lat.last_levels_us) / 1000.0);
        }
        self.lat.last_levels_us = now_us;
    }

    fn latency_view(&self, now_us: f64) -> Value {
        let st = |r: &Rolling| r.stats(now_us);
        let with_compute = |a: Option<Stats>, c: Option<Stats>| {
            a.map(|a| {
                let mut v = serde_json::to_value(a).unwrap_or_default();
                v["compute_p50"] = c.map(|c| c.p50).into();
                v
            })
        };
        serde_json::json!({
            "packet_age_ms": st(&self.lat.packet_age),
            "packet_age_synced": self.lat.age_synced,
            "calls_ms": with_compute(st(&self.lat.calls), st(&self.lat.calls_compute)),
            "calls_wide": self.lat.calls_wide,
            "calls_early_changed": self.early_changed,
            "probes_ms": with_compute(st(&self.lat.probes), st(&self.lat.probes_compute)),
            "levels_hz": self.lat.levels.rate_hz(now_us).map(|h| (h * 10.0).round() / 10.0),
            "levels_interval_ms": st(&self.lat.levels),
        })
    }

    /// The device's latest BMP388 air reading: (raw temp_c, age of the report in ms).
    /// None without a fresh report (older than 15 s) or without `env.temp_c`.
    pub fn air_temp_c(&self, now_us: f64) -> Option<(f64, f64)> {
        let (t, v) = self.telemetry.as_ref()?;
        let age_ms = (now_us - t) / 1000.0;
        if age_ms > 15_000.0 {
            return None;
        }
        let c = v.get("env")?.get("temp_c")?.as_f64()?;
        (-20.0..=60.0).contains(&c).then_some((c, age_ms))
    }

    /// Firmware version from the latest telemetry report (`fw`), if any.
    pub fn firmware(&self) -> Option<String> {
        self.telemetry.as_ref()?.1.get("fw")?.as_str().map(String::from)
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
                "dup_packets": self.dup_packets,
                "transport": self.transport(now_us),
                "ws": {
                    "open": self.ws.open,
                    "connected_ms": (self.ws.open > 0).then(|| age(self.ws.opened_us)),
                    "connects": self.ws.connects,
                    "frames": self.ws.frames,
                    "packets": self.ws.packets,
                    "bytes": self.ws.bytes,
                    "rejected": self.ws.rejected,
                    "acks": self.ws.acks,
                    "cmd_pushes": self.ws.cmd_pushes,
                    "last_frame_age_ms": if self.ws.last_frame_us > 0.0 { Some(age(self.ws.last_frame_us)) } else { None },
                    "last_close": self.ws.last_close.as_ref().map(|(t, w)| serde_json::json!({"age_ms": age(*t), "reason": w})),
                },
            },
            "latency": self.latency_view(now_us),
            "telemetry": self.telemetry.as_ref().map(|(t, v)| serde_json::json!({
                "age_ms": age(*t),
                "fresh": now_us - t < TELEMETRY_STALE_MS * 1000.0,
                "data": v,
            })),
            "log": log,
            "command": {
                // Firmware >= 0.2.5 reports cmd_ack in its telemetry.
                "supported": self.telemetry.as_ref().is_some_and(|(_, v)| v.get("cmd_ack").is_some()),
                "pending": self.command.as_ref().map(|(id, name, t)| serde_json::json!({"id": id, "name": name, "age_ms": age(*t)})),
                "last": self.command_outcome.as_ref().map(|(id, name, out, t)| serde_json::json!({"id": id, "name": name, "outcome": out, "age_ms": age(*t)})),
            },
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
    fn remote_commands_delivered_acked_and_expired() {
        let mut d = Diag::default();
        let t0 = 1.0e15;
        assert!(d.queue_command(t0, "reboot").is_err());
        let id = d.queue_command(t0, "start").unwrap();
        assert_eq!(d.pending_command(t0 + 1e6), Some((id, "start".to_string())));
        // Old firmware (no cmd_ack) never clears it; the UI shows unsupported.
        d.telemetry(t0 + 2e6, json!({"run": false})).unwrap();
        assert_eq!(d.view(t0 + 2e6)["command"]["supported"], false);
        assert!(d.pending_command(t0 + 3e6).is_some());
        // An ack for an older id does not clear it; the matching one does.
        d.telemetry(t0 + 4e6, json!({"cmd_ack": id - 1})).unwrap();
        assert!(d.pending_command(t0 + 4e6).is_some());
        d.telemetry(t0 + 5e6, json!({"cmd_ack": id, "run": true})).unwrap();
        assert!(d.pending_command(t0 + 5e6).is_none());
        let v = d.view(t0 + 6e6);
        assert_eq!(v["command"]["supported"], true);
        assert_eq!(v["command"]["last"]["outcome"], "ok");
        // Ids stay monotonic even when queued in the same millisecond.
        let a = d.queue_command(t0 + 7e6, "stop").unwrap();
        let b = d.queue_command(t0 + 7e6, "stop").unwrap();
        assert!(b > a);
        // Unacknowledged commands expire after 30 s.
        assert!(d.pending_command(t0 + 38e6).is_none());
        assert_eq!(d.view(t0 + 38e6)["command"]["last"]["outcome"], "expired");
    }

    #[test]
    fn transport_and_latency_view() {
        let mut d = Diag::default();
        let t0 = 1.0e15;
        assert!(d.view(t0)["server"]["transport"].is_null());
        d.post_ok(t0, 3);
        assert_eq!(d.transport(t0 + 1e6), Some("post"));
        d.ws_opened(t0 + 2e6, "dev");
        d.ws_frame(t0 + 2.1e6, 900, 1);
        assert_eq!(d.transport(t0 + 2.2e6), Some("ws"));
        // Packet ages: absolute (SNTP) ones; relative ones replace them, not mix.
        for i in 0..50 {
            d.packet_age(t0 + 3e6 + i as f64 * 20e3, 30.0 + i as f64, true);
        }
        let v = d.view(t0 + 4e6);
        assert_eq!(v["latency"]["packet_age_ms"]["n"], 50);
        assert_eq!(v["latency"]["packet_age_ms"]["p50"], 55.0);
        assert_eq!(v["latency"]["packet_age_synced"], true);
        d.packet_age(t0 + 4.1e6, 5.0, false);
        assert_eq!(d.view(t0 + 4.2e6)["latency"]["packet_age_ms"]["n"], 1);
        d.call_latency(t0 + 5e6, 240.0, 80.0, false);
        d.probe_latency(t0 + 6e6, 480.0, 360.0);
        let v = d.view(t0 + 7e6);
        assert_eq!(v["latency"]["calls_ms"]["p50"], 240.0);
        assert_eq!(v["latency"]["calls_ms"]["compute_p50"], 80.0);
        assert_eq!(v["latency"]["probes_ms"]["last"], 480.0);
        // The WebSocket closes: transport falls back to whatever delivered last.
        d.ws_closed(t0 + 8e6, "receive error");
        assert_eq!(d.view(t0 + 8e6)["server"]["ws"]["open"], 0);
        assert_eq!(d.transport(t0 + 20e6), None);
        d.ws_rejected(t0 + 21e6, "packet: Crc");
        assert_eq!(d.view(t0 + 21e6)["server"]["ws"]["rejected"], 1);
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
