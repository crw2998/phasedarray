//! Thin wrapper over the `esp_websocket_client` component (ESP component
//! registry, pinned in Cargo.toml) for the streaming uplink.
//!
//! * TLS with the ESP-IDF CA bundle (wss://), `Authorization: Bearer` on the
//!   upgrade request.
//! * The client's own reconnect is off: `uplink.rs` owns the connection
//!   state machine (backoff, POST fallback) and makes a new client per
//!   connection attempt.
//! * Incoming text frames (acks, commands, rejects) are queued here by the
//!   client task's event handler and processed by the uplink thread, the
//!   only thread that touches the ring's sending side.
//! * Keep-alive: the client pings every 10 s (pong timeout 30 s). The uplink
//!   also sends its own pings carrying a timestamp; the echoed pong gives
//!   `ws_rtt_ms`.
//! * TCP_NODELAY (0.3.3): the client never sets it, and with Nagle each
//!   ~0.9 kB 20 ms frame can wait for the peer's (delayed) ACK. We build
//!   the client's transport ourselves (SSL or TCP + WS, configured exactly as
//!   esp_websocket_client 1.4.0 does for itself) and pass it as
//!   `ext_transport`, so the socket is ours to set options on once
//!   connected.

use esp_idf_svc::sys;
use std::collections::VecDeque;
use std::ffi::{c_void, CString};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::{Arc, Mutex};

/// Largest server text frame kept (acks/commands are < 200 bytes).
const MAX_TEXT: usize = 1024;
/// Our RTT pings carry this tag + an 8-byte esp_timer timestamp.
const PING_TAG: &[u8; 4] = b"pacl";

#[derive(Default)]
pub struct Shared {
    pub connected: AtomicBool,
    /// Disconnected, closed or errored since the client started.
    pub lost: AtomicBool,
    pub rtt_ms: AtomicU32,
    texts: Mutex<VecDeque<Vec<u8>>>,
    partial: Mutex<Vec<u8>>,
}

impl Shared {
    /// Next complete text frame from the server.
    pub fn pop_text(&self) -> Option<Vec<u8>> {
        self.texts.lock().ok()?.pop_front()
    }
}

pub struct WsClient {
    handle: sys::esp_websocket_client_handle_t,
    shared: Arc<Shared>,
    arg: *const Shared,
    /// Our transport chain (SSL/TCP + WS), destroyed after the client.
    transports: sys::esp_transport_list_handle_t,
    ws: sys::esp_transport_handle_t,
    _strings: (CString, CString, CString),
}

// The handle is only used from the owning (uplink) thread; the event handler
// touches `Shared` only.
unsafe impl Send for WsClient {}

fn now_us() -> i64 {
    unsafe { sys::esp_timer_get_time() }
}

unsafe extern "C" fn on_event(arg: *mut c_void, _base: sys::esp_event_base_t, id: i32, data: *mut c_void) {
    let shared = &*(arg as *const Shared);
    match id {
        x if x == sys::esp_websocket_event_id_t_WEBSOCKET_EVENT_CONNECTED as i32 => {
            shared.connected.store(true, Ordering::SeqCst);
        }
        x if x == sys::esp_websocket_event_id_t_WEBSOCKET_EVENT_DISCONNECTED as i32
            || x == sys::esp_websocket_event_id_t_WEBSOCKET_EVENT_CLOSED as i32
            || x == sys::esp_websocket_event_id_t_WEBSOCKET_EVENT_ERROR as i32 =>
        {
            shared.connected.store(false, Ordering::SeqCst);
            shared.lost.store(true, Ordering::SeqCst);
        }
        x if x == sys::esp_websocket_event_id_t_WEBSOCKET_EVENT_DATA as i32 && !data.is_null() => {
            let d = &*(data as *const sys::esp_websocket_event_data_t);
            if d.data_ptr.is_null() || d.data_len < 0 {
                return;
            }
            let bytes = std::slice::from_raw_parts(d.data_ptr as *const u8, d.data_len as usize);
            match d.op_code {
                // Pong to one of our RTT pings: tag + timestamp echoed back.
                0x0a => {
                    if bytes.len() == 12 && &bytes[..4] == PING_TAG {
                        let t = i64::from_le_bytes(bytes[4..12].try_into().unwrap());
                        let rtt = ((now_us() - t) / 1000).clamp(0, u32::MAX as i64) as u32;
                        shared.rtt_ms.store(rtt, Ordering::Relaxed);
                    }
                }
                // Text, or a continuation of one (the client delivers a
                // frame larger than its buffer in pieces).
                0x01 | 0x00 => {
                    let Ok(mut part) = shared.partial.lock() else { return };
                    if d.payload_offset == 0 {
                        part.clear();
                    }
                    if part.len() + bytes.len() <= MAX_TEXT {
                        part.extend_from_slice(bytes);
                    }
                    let complete = d.payload_offset as i64 + d.data_len as i64 >= d.payload_len as i64;
                    if complete && d.fin {
                        let msg = std::mem::take(&mut *part);
                        if let Ok(mut q) = shared.texts.lock() {
                            if q.len() < 64 {
                                q.push_back(msg);
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        _ => {}
    }
}

impl WsClient {
    /// Start connecting to `uri` (wss://...). Returns at once; poll
    /// `shared().connected` / `.lost`.
    pub fn start(uri: &str, token: &str) -> Result<Self, String> {
        let uri_c = CString::new(uri).map_err(|_| "bad uri")?;
        let headers = CString::new(format!("Authorization: Bearer {token}\r\n")).map_err(|_| "bad token")?;
        let tls = uri.starts_with("wss://");
        let after_scheme = uri.split_once("://").map_or(uri, |(_, r)| r);
        let path = after_scheme.find('/').map_or("/", |i| &after_scheme[i..]);
        let path_c = CString::new(path).map_err(|_| "bad path")?;
        // The transport esp_websocket_client would build for itself (1.4.0,
        // esp_websocket_client_create_transport), but ours.
        let (transports, ws) = unsafe {
            let list = sys::esp_transport_list_init();
            let base = if tls {
                let ssl = sys::esp_transport_ssl_init();
                sys::esp_transport_set_default_port(ssl, 443);
                sys::esp_transport_ssl_crt_bundle_attach(ssl, Some(sys::esp_crt_bundle_attach));
                sys::esp_transport_list_add(list, ssl, c"_ssl".as_ptr());
                ssl
            } else {
                let tcp = sys::esp_transport_tcp_init();
                sys::esp_transport_set_default_port(tcp, 80);
                sys::esp_transport_list_add(list, tcp, c"_tcp".as_ptr());
                tcp
            };
            let ws = sys::esp_transport_ws_init(base);
            sys::esp_transport_set_default_port(ws, if tls { 443 } else { 80 });
            sys::esp_transport_list_add(list, ws, if tls { c"wss".as_ptr() } else { c"ws".as_ptr() });
            let wcfg = sys::esp_transport_ws_config_t {
                ws_path: path_c.as_ptr(),
                headers: headers.as_ptr(),
                propagate_control_frames: true,
                ..Default::default()
            };
            if base.is_null() || ws.is_null() || sys::esp_transport_ws_set_config(ws, &wcfg) != sys::ESP_OK {
                sys::esp_transport_list_destroy(list);
                return Err("WebSocket transport setup failed".into());
            }
            (list, ws)
        };
        let cfg = sys::esp_websocket_client_config_t {
            ext_transport: ws,
            uri: uri_c.as_ptr(),
            headers: headers.as_ptr(),
            crt_bundle_attach: Some(sys::esp_crt_bundle_attach),
            disable_auto_reconnect: true,
            buffer_size: 4096,
            task_stack: 6144,
            task_prio: 9,
            ping_interval_sec: 10,
            pingpong_timeout_sec: 30,
            network_timeout_ms: 10_000,
            ..Default::default()
        };
        let handle = unsafe { sys::esp_websocket_client_init(&cfg) };
        if handle.is_null() {
            unsafe { sys::esp_transport_list_destroy(transports) };
            return Err("esp_websocket_client_init failed".into());
        }
        let shared = Arc::new(Shared::default());
        let arg = Arc::into_raw(shared.clone());
        let me = Self { handle, shared, arg, transports, ws, _strings: (uri_c, headers, path_c) };
        let e = unsafe { sys::esp_websocket_register_events(handle, sys::esp_websocket_event_id_t_WEBSOCKET_EVENT_ANY, Some(on_event), arg as *mut c_void) };
        if e != sys::ESP_OK {
            return Err(format!("esp_websocket_register_events: {e}"));
        }
        let e = unsafe { sys::esp_websocket_client_start(handle) };
        if e != sys::ESP_OK {
            return Err(format!("esp_websocket_client_start: {e}"));
        }
        Ok(me)
    }

    /// The connected socket's descriptor (-1 if none).
    pub fn socket(&self) -> i32 {
        unsafe { sys::esp_transport_get_socket(self.ws) }
    }

    pub fn shared(&self) -> &Shared {
        &self.shared
    }

    pub fn is_connected(&self) -> bool {
        self.shared.connected.load(Ordering::SeqCst) && unsafe { sys::esp_websocket_client_is_connected(self.handle) }
    }

    /// One binary frame (one PAC1 packet). False on timeout or error.
    pub fn send_bin(&self, data: &[u8], timeout_ms: u32) -> bool {
        let n = unsafe { sys::esp_websocket_client_send_bin(self.handle, data.as_ptr() as *const _, data.len() as _, timeout_ms) };
        n >= 0 && n as usize == data.len()
    }

    pub fn send_text(&self, data: &str, timeout_ms: u32) -> bool {
        let n = unsafe { sys::esp_websocket_client_send_text(self.handle, data.as_ptr() as *const _, data.len() as _, timeout_ms) };
        n >= 0 && n as usize == data.len()
    }

    /// A ping carrying a timestamp; its pong sets `rtt_ms`.
    pub fn send_rtt_ping(&self) -> bool {
        let mut p = [0u8; 12];
        p[..4].copy_from_slice(PING_TAG);
        p[4..].copy_from_slice(&now_us().to_le_bytes());
        let n = unsafe {
            sys::esp_websocket_client_send_with_opcode(self.handle, sys::ws_transport_opcodes_WS_TRANSPORT_OPCODES_PING, p.as_ptr(), p.len() as _, 1000)
        };
        n >= 0
    }
}

impl Drop for WsClient {
    fn drop(&mut self) {
        unsafe {
            // destroy stops the client task (no more events), then frees it;
            // the external transport is ours to free afterwards.
            sys::esp_websocket_client_destroy(self.handle);
            sys::esp_transport_list_destroy(self.transports);
            drop(Arc::from_raw(self.arg));
        }
    }
}
