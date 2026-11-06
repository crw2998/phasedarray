//! Rust-owned Wi-Fi sessions and verified HTTPS upload transport.
//! ESP-IDF owns the radio/TLS drivers; no private driver layouts are accessed.
use anyhow::{ensure, Context, Result};
use array_stream_rust::{
    config::Config,
    response::{read_http_json, upload_receipt},
    wire::{FRAME_BYTES, RATE},
};
use esp_idf_svc::{
    eventloop::{EspSystemEventLoop, EspSystemSubscription},
    hal::modem::Modem,
    http::{
        client::{Configuration as HttpConfiguration, EspHttpConnection, FollowRedirectsPolicy},
        Method,
    },
    netif::IpEvent,
    sntp::EspSntp,
    sys,
    tls::{Config as TlsConfiguration, EspTls, InternalSocket},
    wifi::{
        AuthMethod, BlockingWifi, ClientConfiguration, Configuration as WifiConfiguration, EspWifi,
        WifiEvent,
    },
};
use serde_json::{json, Value};
use std::{
    ffi::c_void,
    io::{self, Read},
    sync::{
        atomic::{AtomicU32, Ordering},
        Arc,
    },
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const IO_TIMEOUT: Duration = Duration::from_secs(5);

pub struct Wifi {
    driver: BlockingWifi<EspWifi<'static>>,
    stack_min: Arc<AtomicU32>,
    _subscription: EspSystemSubscription<'static>,
    _ip_subscription: EspSystemSubscription<'static>,
}

impl Wifi {
    pub fn new(modem: Modem<'static>) -> Result<Self> {
        let event_loop = EspSystemEventLoop::take()?;
        let stack_min = Arc::new(AtomicU32::new(u32::MAX));
        let observed = Arc::clone(&stack_min);
        let subscription = event_loop.subscribe::<WifiEvent, _>(move |_| {
            // IDF's Xtensa StackType_t is one byte; this API reports bytes.
            let free = unsafe { sys::uxTaskGetStackHighWaterMark(std::ptr::null_mut()) };
            observed.fetch_min(free as u32, Ordering::Relaxed);
        })?;
        let ip_observed = Arc::clone(&stack_min);
        let ip_subscription = event_loop.subscribe::<IpEvent, _>(move |_| {
            let free = unsafe { sys::uxTaskGetStackHighWaterMark(std::ptr::null_mut()) };
            ip_observed.fetch_min(free as u32, Ordering::Relaxed);
        })?;
        // None disables Wi-Fi NVS storage. Credentials remain in RAM.
        let driver = EspWifi::new(modem, event_loop.clone(), None)?;
        sys::esp!(unsafe { sys::esp_wifi_set_storage(sys::wifi_storage_t_WIFI_STORAGE_RAM) })?;
        Ok(Self {
            driver: BlockingWifi::wrap(driver, event_loop)?,
            stack_min,
            _subscription: subscription,
            _ip_subscription: ip_subscription,
        })
    }

    pub fn connect(&mut self, config: &Config) -> Result<()> {
        let auth_method = if config.wifi_password.is_empty() {
            AuthMethod::None
        } else {
            AuthMethod::WPA2Personal
        };
        self.driver
            .set_configuration(&WifiConfiguration::Client(ClientConfiguration {
                ssid: config
                    .wifi_ssid
                    .as_str()
                    .try_into()
                    .map_err(|_| anyhow::anyhow!("Wi-Fi SSID exceeds driver capacity"))?,
                password: config
                    .wifi_password
                    .as_str()
                    .try_into()
                    .map_err(|_| anyhow::anyhow!("Wi-Fi password exceeds driver capacity"))?,
                auth_method,
                ..Default::default()
            }))?;
        if !config.wifi_password.is_empty() {
            // The current safe wrapper leaves SAE's PWE method unspecified.
            // Preserve the tested C firmware's WPA2/WPA3 station configuration
            // using the public SDK API, without persisting credentials.
            let mut station = sys::wifi_config_t::default();
            sys::esp!(unsafe {
                sys::esp_wifi_get_config(sys::wifi_interface_t_WIFI_IF_STA, &mut station)
            })?;
            station.sta.sae_pwe_h2e = sys::wifi_sae_pwe_method_t_WPA3_SAE_PWE_BOTH;
            station.sta.pmf_cfg.capable = true;
            sys::esp!(unsafe {
                sys::esp_wifi_set_config(sys::wifi_interface_t_WIFI_IF_STA, &mut station)
            })?;
        }
        println!("ARRAY NOTE connecting to 2.4 GHz Wi-Fi...");
        self.driver.wifi_mut().start()?;
        self.driver.wifi_wait_while(
            || self.driver.wifi().is_started().map(|started| !started),
            Some(IO_TIMEOUT),
        )?;
        sys::esp!(unsafe { sys::esp_wifi_set_ps(sys::wifi_ps_type_t_WIFI_PS_NONE) })?;
        self.driver.connect()?;
        self.driver.wait_netif_up()?;
        let ap = self.driver.wifi().get_ap_info()?;
        println!(
            "ARRAY NOTE Wi-Fi RSSI={} dBm channel={}; sys_evt minimum free stack={} bytes",
            ap.signal_strength,
            ap.channel,
            self.event_stack_free()
        );
        if SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs() < 1_735_689_600 {
            println!("ARRAY NOTE synchronizing time for certificate verification.");
            let _sntp = EspSntp::new_default()?;
            let deadline = Instant::now() + Duration::from_secs(20);
            while SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs() < 1_735_689_600 {
                ensure!(Instant::now() < deadline, "SNTP synchronization timed out");
                thread::sleep(Duration::from_millis(100));
            }
        }
        Ok(())
    }

    pub fn stop(&mut self) -> Result<()> {
        if self.driver.is_started()? {
            self.driver.wifi_mut().stop()?;
            self.driver
                .wifi_wait_while(|| self.driver.wifi().is_started(), Some(IO_TIMEOUT))?;
        }
        Ok(())
    }

    pub fn event_stack_free(&self) -> u32 {
        match self.stack_min.load(Ordering::Relaxed) {
            u32::MAX => 0,
            value => value,
        }
    }
}

impl Drop for Wifi {
    fn drop(&mut self) {
        let _ = self.stop();
    }
}

fn post_json(config: &Config, path: &str, body: &Value, expected_status: u16) -> Result<Value> {
    let mut connection = EspHttpConnection::new(&HttpConfiguration {
        buffer_size: Some(2048),
        buffer_size_tx: Some(2048),
        timeout: Some(IO_TIMEOUT),
        follow_redirects_policy: FollowRedirectsPolicy::FollowNone,
        crt_bundle_attach: Some(sys::esp_crt_bundle_attach),
        ..Default::default()
    })?;
    let url = format!("{}{path}", config.upload_url);
    let authorization = format!("Bearer {}", config.upload_password);
    let body = serde_json::to_vec(body)?;
    let length = body.len().to_string();
    connection.initiate_request(
        Method::Post,
        &url,
        &[
            ("Authorization", &authorization),
            ("Content-Type", "application/json"),
            ("Content-Length", &length),
            ("Connection", "close"),
        ],
    )?;
    let mut position = 0;
    while position < body.len() {
        let written = connection.write(&body[position..])?;
        ensure!(written > 0, "Receiver JSON write made no progress");
        position += written;
    }
    connection.initiate_response()?;
    let status = connection.status();
    ensure!(status == expected_status, "Receiver HTTP status={status}");
    // The library handles any HTTP framing. Bound allocation independently.
    let mut response = Vec::with_capacity(512);
    let mut scratch = [0; 256];
    loop {
        let received = connection.read(&mut scratch)?;
        if received == 0 {
            break;
        }
        ensure!(
            response.len() + received <= 2048,
            "Receiver JSON exceeds limit"
        );
        response.extend_from_slice(&scratch[..received]);
    }
    serde_json::from_slice(&response).context("Invalid receiver JSON")
}

pub struct Receipt {
    pub bytes: u32,
    pub crc32: u32,
}

pub struct Session {
    pub id: String,
    pub upload: Upload,
}

impl Session {
    pub fn begin(config: &Config) -> Result<Self> {
        let mut mac = [0u8; 6];
        sys::esp!(unsafe {
            sys::esp_wifi_get_mac(sys::wifi_interface_t_WIFI_IF_STA, mac.as_mut_ptr())
        })?;
        let device = format!(
            "esp32s3-rust-{:02x}{:02x}{:02x}{:02x}{:02x}{:02x}",
            mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]
        );
        let expected = config.seconds * RATE * FRAME_BYTES as u32;
        let response = post_json(
            config,
            "/v1/captures",
            &json!({"seconds": config.seconds, "device_id": device}),
            201,
        )?;
        let id = response
            .get("id")
            .and_then(Value::as_str)
            .context("Receiver session ID missing")?;
        ensure!(
            id.len() == 32
                && id
                    .bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)),
            "Invalid receiver session ID"
        );
        ensure!(
            response.get("bytes").and_then(Value::as_u64) == Some(u64::from(expected)),
            "Receiver session dimensions differ"
        );
        let upload = Upload::open(config, id, expected)?;
        Ok(Self {
            id: id.to_owned(),
            upload,
        })
    }
}

pub struct Upload {
    tls: EspTls<InternalSocket>,
    expected: u32,
    sent: u32,
}

impl Upload {
    fn open(config: &Config, id: &str, expected: u32) -> Result<Self> {
        let endpoint = config.endpoint()?;
        let mut tls = EspTls::new()?;
        tls.connect(
            &endpoint.host,
            endpoint.port,
            &TlsConfiguration {
                timeout_ms: IO_TIMEOUT.as_millis() as u32,
                use_crt_bundle_attach: true,
                skip_common_name: false,
                ..Default::default()
            },
        )?;
        let mut socket = -1;
        sys::esp!(unsafe { sys::esp_tls_get_conn_sockfd(tls.context_handle(), &mut socket) })?;
        ensure!(socket >= 0, "TLS connection has no socket");
        let enabled: i32 = 1;
        let set = unsafe {
            sys::lwip_setsockopt(
                socket,
                sys::IPPROTO_TCP as _,
                sys::TCP_NODELAY as _,
                &enabled as *const _ as *const c_void,
                std::mem::size_of_val(&enabled) as _,
            )
        };
        ensure!(
            set == 0,
            "Cannot set upload TCP_NODELAY: {}",
            io::Error::last_os_error()
        );
        let mut actual: i32 = 0;
        let mut length = std::mem::size_of_val(&actual) as sys::socklen_t;
        let get = unsafe {
            sys::lwip_getsockopt(
                socket,
                sys::IPPROTO_TCP as _,
                sys::TCP_NODELAY as _,
                &mut actual as *mut _ as *mut c_void,
                &mut length,
            )
        };
        ensure!(
            get == 0 && actual != 0,
            "Upload TCP_NODELAY readback failed"
        );
        // TCP_SNDBUF is not implemented by the pinned lwIP sockets API. This
        // value is the compiled default, rather than a fabricated socket query.
        println!(
            "ARRAY NOTE Rust upload TCP_NODELAY={} configured_send_bytes={} TLS_record_bytes={}",
            actual,
            sys::CONFIG_LWIP_TCP_SND_BUF_DEFAULT,
            sys::CONFIG_MBEDTLS_SSL_OUT_CONTENT_LEN
        );
        let authority = if endpoint.port == 443 {
            endpoint.host.clone()
        } else {
            format!("{}:{}", endpoint.host, endpoint.port)
        };
        let path = format!(
            "{}/v1/captures/{id}/audio",
            endpoint.path.trim_end_matches('/')
        );
        let headers = format!("POST {path} HTTP/1.1\r\nHost: {authority}\r\nAuthorization: Bearer {}\r\nContent-Type: application/octet-stream\r\nContent-Length: {expected}\r\nConnection: close\r\n\r\n", config.upload_password);
        let mut upload = Self {
            tls,
            expected,
            sent: 0,
        };
        upload.write_bytes(headers.as_bytes())?;
        Ok(upload)
    }

    fn write_bytes(&mut self, mut bytes: &[u8]) -> Result<()> {
        while !bytes.is_empty() {
            let written = self.tls.write(bytes)?;
            ensure!(written > 0, "Upload TLS write made no progress");
            bytes = &bytes[written..];
        }
        Ok(())
    }

    pub fn write_all(&mut self, bytes: &[u8]) -> Result<()> {
        ensure!(
            u64::from(self.sent) + bytes.len() as u64 <= u64::from(self.expected),
            "Upload exceeds declared PCM length"
        );
        self.write_bytes(bytes)?;
        self.sent += bytes.len() as u32;
        Ok(())
    }

    pub fn bytes_sent(&self) -> u32 {
        self.sent
    }

    pub fn finish(mut self, expected_bytes: u32) -> Result<Receipt> {
        ensure!(
            self.expected == expected_bytes && self.sent == expected_bytes,
            "Upload body is incomplete"
        );
        let reply = read_http_json(&mut TlsReader(&mut self.tls))?;
        ensure!(
            reply.status == 200,
            "Receiver upload HTTP status={}",
            reply.status
        );
        let (bytes, crc32) = upload_receipt(&reply.body, expected_bytes)?;
        Ok(Receipt { bytes, crc32 })
    }
}

struct TlsReader<'a>(&'a mut EspTls<InternalSocket>);

impl Read for TlsReader<'_> {
    fn read(&mut self, bytes: &mut [u8]) -> io::Result<usize> {
        self.0.read(bytes).map_err(io::Error::other)
    }
}

pub fn finalize(
    config: &Config,
    id: &str,
    frames: u32,
    crc32: u32,
    capture_ok: bool,
    sd_ok: bool,
    metrics: Value,
) -> Result<bool> {
    let reply = post_json(
        config,
        &format!("/v1/captures/{id}/finish"),
        &json!({"frames":frames,"crc32":crc32,"capture_ok":capture_ok,"sd_ok":sd_ok,"metrics":metrics}),
        200,
    )?;
    let verified = reply
        .get("verified")
        .and_then(Value::as_bool)
        .context("Receiver verification flag missing")?;
    if verified {
        ensure!(
            reply.get("crc32").and_then(Value::as_u64) == Some(u64::from(crc32)),
            "Receiver final CRC differs from source"
        );
    }
    Ok(verified)
}
