//! Device uplink over a WebSocket: `GET /api/ingest/ws` (upgrade), device
//! token in the `Authorization: Bearer` header as for `POST /api/ingest`.
//!
//! Device -> server
//! * binary message: one PAC1 packet (`pacal_proto::packet`; several
//!   concatenated packets are accepted too). Fed to `State::ingest` like a
//!   POST body. Packets the server already holds (a resend after a reconnect)
//!   or of an epoch that was already replaced are ignored, so resending is
//!   always safe. Messages over 4 KB arrive fragmented; tungstenite
//!   reassembles them (limit `MAX_MESSAGE_BYTES`).
//! * text message: a JSON object.
//!   - telemetry (no `t`, or `"t":"telemetry"`): the same body as
//!     `POST /api/ingest/status` (`Diag::telemetry`, including `cmd_ack` /
//!     `cmd_result`);
//!   - `{"t":"cmd_ack","id":N,"result":"ok"}`: a command ran (optional; the
//!     telemetry fields do the same);
//!   - `{"t":"ping","c":X}`: answered with `{"t":"pong","c":X,"s":server_us}`.
//! * WebSocket ping: answered with a pong echoing the payload (tungstenite).
//!
//! Server -> device (text)
//! * `{"t":"ack","boot_id":B,"epoch":E,"end_frame":F}`: the server holds (or
//!   will never need) every frame of boot B, epoch E before F. Sent at most
//!   every `ACK_INTERVAL_MS` while binary messages arrive (duplicates
//!   included), after the last one, and once on connect if a stream exists.
//!   If the newest packet belonged to an epoch the server already replaced,
//!   that epoch's ack comes first, then the current stream's.
//! * `{"t":"cmd","id":N,"name":"start"|"stop"}`: pushed as soon as the web
//!   app queues it, on connect while one is pending, and again after
//!   telemetry while it is still not acknowledged (the device runs each id
//!   once). POST devices keep getting it in the telemetry response.
//! * `{"t":"reject","boot_id":B,"epoch":E,"first_frame":F,"reason":"..."}`:
//!   a binary message that did not parse (B/E/F null if its header did not
//!   either); counted in the diagnostics. The device drops that packet.
//! * `{"t":"error","error":"..."}`: a text message that was not understood.
//!
//! The server closes a connection that has been silent for `IDLE_TIMEOUT_S`,
//! or whose device token was revoked (checked every `TOKEN_RECHECK_S`).

use crate::state::{msg, now_us, Shared};
use axum::extract::ws::{Message, WebSocket};
use pacal_proto::packet::{self, Packet, PacketHeader};
use serde_json::{json, Value};
use std::time::Duration;

/// Acks at most this often while data flows (the device needs one at least
/// every 250 ms).
pub const ACK_INTERVAL_MS: u64 = 100;
/// Largest binary or text message accepted (a 1 s raw packet is ~770 kB).
pub const MAX_MESSAGE_BYTES: usize = 1 << 20;
/// A connection with nothing received for this long is closed (the device
/// pings every 10 s and sends telemetry every ~2 s).
pub const IDLE_TIMEOUT_S: u64 = 35;
/// The device token is checked again this often while connected.
pub const TOKEN_RECHECK_S: u64 = 30;

/// Parse one binary message: its packets with their raw bytes, or the reject
/// message and the error text for the first packet that fails.
fn parse_frame(b: &[u8]) -> Result<Vec<(Packet, std::ops::Range<usize>)>, (String, String)> {
    let mut out = Vec::new();
    let mut off = 0usize;
    while off < b.len() {
        match packet::parse(&b[off..]) {
            Ok((p, used)) => {
                out.push((p, off..off + used));
                off += used;
            }
            Err(e) => {
                let hd = PacketHeader::parse(&b[off..]).ok();
                let reason = format!("{e} (message {} bytes, packet at byte {off})", b.len());
                let m = msg(
                    "reject",
                    json!({
                        "boot_id": hd.as_ref().map(|h| h.boot_id),
                        "epoch": hd.as_ref().map(|h| h.epoch),
                        "first_frame": hd.as_ref().map(|h| h.first_frame),
                        "reason": reason,
                    }),
                );
                let detail = match hd {
                    Some(h) => format!("{reason}; header boot {:08x} epoch {} first_frame {} frames {}", h.boot_id, h.epoch, h.first_frame, h.frames),
                    None => reason,
                };
                return Err((m, detail));
            }
        }
    }
    if out.is_empty() {
        return Err((msg("reject", json!({"boot_id": null, "epoch": null, "first_frame": null, "reason": "empty message"})), "empty binary message".into()));
    }
    Ok(out)
}

fn ack_msg(boot_id: u32, epoch: u32, end_frame: u64) -> String {
    msg("ack", json!({"boot_id": boot_id, "epoch": epoch, "end_frame": end_frame}))
}

fn cmd_msg(id: u64, name: &str) -> String {
    msg("cmd", json!({"id": id, "name": name}))
}

/// Acks to send now: the epoch of the newest packet if it was replaced
/// already, then the current stream.
fn acks(st: &Shared, last_key: Option<(u32, u32)>) -> Vec<String> {
    let s = st.lock().unwrap();
    let mut out = Vec::new();
    let cur = s.device.stream.as_ref().map(|x| (x.boot_id, x.epoch, x.end_frame));
    if let Some((b, e)) = last_key {
        if cur.map(|c| (c.0, c.1)) != Some((b, e)) {
            if let Some(f) = s.ack_for(b, e) {
                out.push(ack_msg(b, e, f));
            }
        }
    }
    if let Some((b, e, f)) = cur {
        out.push(ack_msg(b, e, f));
    }
    out
}

/// What a text message asks the server to send back.
fn handle_text(st: &Shared, label: &str, t: &str) -> Vec<String> {
    let now = now_us();
    if t.len() > crate::diag::TELEMETRY_MAX_BYTES {
        return vec![msg("error", json!({"error": format!("text message over {} bytes", crate::diag::TELEMETRY_MAX_BYTES)}))];
    }
    let mut v: Value = match serde_json::from_str(t) {
        Ok(v) => v,
        Err(e) => return vec![msg("error", json!({"error": format!("text message JSON: {e}")}))],
    };
    let kind = v.get("t").and_then(Value::as_str).map(str::to_string);
    match kind.as_deref() {
        Some("ping") => vec![msg("pong", json!({"c": v.get("c").cloned().unwrap_or(Value::Null), "s": now}))],
        Some("cmd_ack") => {
            let mut s = st.lock().unwrap();
            match v.get("id").and_then(Value::as_u64) {
                Some(id) => {
                    s.device.diag.command_acked(now, id, v.get("result").and_then(Value::as_str));
                    let d = s.device_status();
                    s.broadcast(d);
                    vec![]
                }
                None => vec![msg("error", json!({"error": "cmd_ack needs an id"}))],
            }
        }
        None | Some("telemetry") | Some("status") => {
            if let Some(o) = v.as_object_mut() {
                o.remove("t");
            }
            let mut s = st.lock().unwrap();
            if s.device.label.is_empty() {
                s.device.label = label.to_string();
            }
            match s.device.diag.telemetry(now, v) {
                // A command still not acknowledged: send it again (the device runs each id once).
                Ok(()) => s.device.diag.pending_command(now).map(|(id, name)| vec![cmd_msg(id, &name)]).unwrap_or_default(),
                Err(e) => vec![msg("error", json!({"error": e}))],
            }
        }
        Some(other) => vec![msg("error", json!({"error": format!("unknown message type '{}'", other.chars().take(20).collect::<String>())}))],
    }
}

/// One device connection, until it closes. `still_valid` re-checks the
/// device token (every `TOKEN_RECHECK_S`): a revoked token ends the connection.
pub async fn run(st: Shared, label: String, still_valid: impl Fn() -> bool + Send, mut socket: WebSocket) {
    let (mut dev_rx, hello) = {
        let mut s = st.lock().unwrap();
        let now = now_us();
        s.device.diag.ws_opened(now, &label);
        if s.device.label.is_empty() {
            s.device.label = label.clone();
        }
        let mut hello = Vec::new();
        if let Some(x) = s.device.stream.as_ref() {
            hello.push(ack_msg(x.boot_id, x.epoch, x.end_frame));
        }
        if let Some((id, name)) = s.device.diag.pending_command(now) {
            hello.push(cmd_msg(id, &name));
        }
        (s.device_tx.subscribe(), hello)
    };
    eprintln!("ingest-ws: device '{label}' connected");
    let mut why = "closed by the device".to_string();
    let mut out: Vec<String> = hello;
    let mut ack_tick = tokio::time::interval(Duration::from_millis(ACK_INTERVAL_MS));
    ack_tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
    let mut last_ack = tokio::time::Instant::now();
    let mut dirty = false;
    let mut last_key: Option<(u32, u32)> = None;
    let idle = Duration::from_secs(IDLE_TIMEOUT_S);
    let mut last_rx = tokio::time::Instant::now();
    let mut last_token_check = tokio::time::Instant::now();
    'conn: loop {
        // Everything queued goes out before waiting again.
        for m in out.drain(..) {
            let is_ack = m.starts_with("{\"t\":\"ack\"");
            let is_cmd = m.starts_with("{\"t\":\"cmd\"");
            if socket.send(Message::Text(m.into())).await.is_err() {
                why = "send failed".into();
                break 'conn;
            }
            let mut s = st.lock().unwrap();
            s.device.diag.ws.acks += is_ack as u64;
            s.device.diag.ws.cmd_pushes += is_cmd as u64;
        }
        tokio::select! {
            m = socket.recv() => {
                last_rx = tokio::time::Instant::now();
                match m {
                    None => break 'conn,
                    Some(Err(e)) => { why = format!("receive error: {e}"); break 'conn; }
                    Some(Ok(Message::Binary(b))) => {
                        let len = b.len();
                        // Decoding (Rice) off the async workers for large messages.
                        let parsed = if len > 64 * 1024 {
                            let b2 = b.clone();
                            tokio::task::spawn_blocking(move || parse_frame(&b2)).await.unwrap_or_else(|_| Err((msg("reject", json!({"boot_id": null, "epoch": null, "first_frame": null, "reason": "decode task failed"})), "decode task failed".into())))
                        } else {
                            parse_frame(&b)
                        };
                        match parsed {
                            Ok(pk) => {
                                last_key = pk.last().map(|(p, _)| (p.header.boot_id, p.header.epoch));
                                let with_raw: Vec<(Packet, &[u8])> = pk.into_iter().map(|(p, r)| (p, &b[r])).collect();
                                let mut s = st.lock().unwrap();
                                s.ingest(&label, &with_raw);
                                s.device.diag.ws_frame(now_us(), len, with_raw.len());
                                dirty = true;
                            }
                            Err((reject, detail)) => {
                                eprintln!("ingest-ws: rejected a message from device '{label}': {detail}");
                                st.lock().unwrap().device.diag.ws_rejected(now_us(), &detail);
                                out.push(reject);
                            }
                        }
                        if dirty && last_ack.elapsed() >= Duration::from_millis(ACK_INTERVAL_MS) {
                            out.extend(acks(&st, last_key));
                            last_ack = tokio::time::Instant::now();
                            dirty = false;
                        }
                    }
                    Some(Ok(Message::Text(t))) => out.extend(handle_text(&st, &label, t.as_str())),
                    Some(Ok(Message::Close(_))) => break 'conn,
                    // Pings are answered by tungstenite (payload echoed); pongs need nothing.
                    Some(Ok(_)) => {}
                }
            }
            _ = ack_tick.tick() => {
                if dirty {
                    out.extend(acks(&st, last_key));
                    last_ack = tokio::time::Instant::now();
                    dirty = false;
                }
                if last_rx.elapsed() > idle {
                    why = format!("nothing received for {IDLE_TIMEOUT_S} s");
                    break 'conn;
                }
                if last_token_check.elapsed() >= Duration::from_secs(TOKEN_RECHECK_S) {
                    last_token_check = tokio::time::Instant::now();
                    if !still_valid() {
                        why = "device token revoked".into();
                        break 'conn;
                    }
                }
            }
            c = dev_rx.recv() => match c {
                Ok(m) => out.push(m),
                Err(tokio::sync::broadcast::error::RecvError::Lagged(_)) => {
                    if let Some((id, name)) = st.lock().unwrap().device.diag.pending_command(now_us()) {
                        out.push(cmd_msg(id, &name));
                    }
                }
                Err(_) => break 'conn,
            },
        }
    }
    let _ = socket.send(Message::Close(None)).await;
    eprintln!("ingest-ws: device '{label}' disconnected: {why}");
    st.lock().unwrap().device.diag.ws_closed(now_us(), &why);
}

#[cfg(test)]
mod tests;
