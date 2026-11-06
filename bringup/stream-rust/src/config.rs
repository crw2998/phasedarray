//! Bounded SD configuration parsing. Errors deliberately exclude credential values.
use anyhow::{bail, ensure, Context, Result};
use serde::Deserialize;
use std::fs::File;
use std::io::Read;
use std::path::Path;

pub const CONFIG_MAX_BYTES: usize = 2048;

// Do not derive Debug or Serialize: this value contains both Wi-Fi and upload secrets.
#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Config {
    pub wifi_ssid: String,
    pub wifi_password: String,
    pub upload_url: String,
    pub upload_password: String,
    pub seconds: u32,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Endpoint {
    pub host: String,
    pub port: u16,
    /// Base path without a trailing slash. Empty for the root endpoint.
    pub path: String,
}

impl Config {
    pub fn read(path: impl AsRef<Path>) -> Result<Self> {
        let file = File::open(path).context("cannot open SD CONFIG.TXT")?;
        let mut bytes = Vec::with_capacity(CONFIG_MAX_BYTES + 1);
        file.take((CONFIG_MAX_BYTES + 1) as u64)
            .read_to_end(&mut bytes)
            .context("cannot read SD CONFIG.TXT")?;
        let parsed = Self::parse(&bytes);
        bytes.fill(0);
        parsed
    }

    pub fn parse(bytes: &[u8]) -> Result<Self> {
        ensure!(
            !bytes.is_empty() && bytes.len() <= CONFIG_MAX_BYTES && !bytes.contains(&0),
            "CONFIG.TXT must be nonempty JSON, at most 2048 bytes, without NUL bytes"
        );
        // serde_json diagnostics can quote an offending string value. Replace them
        // rather than exposing a password in the serial log's error chain.
        let mut value: Self = serde_json::from_slice(bytes)
            .map_err(|_| anyhow::anyhow!("invalid CONFIG.TXT JSON, fields or value types"))?;
        ensure!(
            valid_text(&value.wifi_ssid, 1, 32),
            "wifi_ssid must be 1..32 UTF-8 bytes without control characters"
        );
        let wifi = value.wifi_password.as_bytes();
        ensure!(
            valid_text(&value.wifi_password, 0, 64)
                && (wifi.is_empty()
                    || (8..=63).contains(&wifi.len())
                    || (wifi.len() == 64 && wifi.iter().all(u8::is_ascii_hexdigit))),
            "wifi_password must be empty, 8..63 bytes, or 64 hexadecimal digits"
        );
        ensure!(
            valid_text(&value.upload_password, 24, 128)
                && value
                    .upload_password
                    .bytes()
                    .all(|byte| byte.is_ascii_graphic()),
            "upload_password must be 24..128 visible ASCII bytes"
        );
        ensure!(
            (1..=300).contains(&value.seconds),
            "seconds must be an integer from 1 to 300"
        );
        value.endpoint()?;
        value.upload_url = value.upload_url.trim_end_matches('/').to_owned();
        Ok(value)
    }

    pub fn endpoint(&self) -> Result<Endpoint> {
        Endpoint::parse(&self.upload_url)
    }
}

fn valid_text(value: &str, minimum: usize, maximum: usize) -> bool {
    (minimum..=maximum).contains(&value.len()) && !value.chars().any(char::is_control)
}

impl Endpoint {
    pub fn parse(url: &str) -> Result<Self> {
        ensure!(
            url.len() <= 383
                && url.is_ascii()
                && !url
                    .bytes()
                    .any(|c| c.is_ascii_control() || c.is_ascii_whitespace())
                && !url.contains(['?', '#', '@', '\\']),
            "upload_url must be an ASCII HTTPS URL without userinfo, query, fragment or whitespace"
        );
        let remainder = url
            .strip_prefix("https://")
            .context("upload_url must start with https://")?;
        let (authority, path) = remainder
            .split_once('/')
            .map(|(authority, path)| (authority, format!("/{path}")))
            .unwrap_or((remainder, String::new()));
        let (host, port) = match authority.split_once(':') {
            Some((host, port)) => {
                ensure!(
                    !port.is_empty() && port.bytes().all(|c| c.is_ascii_digit()),
                    "upload_url has an invalid port"
                );
                let port: u16 = port.parse().context("upload_url port is out of range")?;
                ensure!(port != 0, "upload_url port cannot be zero");
                (host, port)
            }
            None => (authority, 443),
        };
        ensure!(
            !host.is_empty() && host.len() <= 253,
            "upload_url needs a valid DNS hostname or IPv4 address"
        );
        for label in host.split('.') {
            if label.is_empty()
                || label.len() > 63
                || label.starts_with('-')
                || label.ends_with('-')
                || !label
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || c == b'-')
            {
                bail!("upload_url needs a valid ASCII DNS hostname or IPv4 address");
            }
        }
        Ok(Self {
            host: host.to_owned(),
            port,
            path: path.trim_end_matches('/').to_owned(),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};

    fn base() -> Value {
        json!({"wifi_ssid":"test-network", "wifi_password":"test-password", "upload_url":"https://receiver.example/", "upload_password":"a-private-upload-password-with-entropy", "seconds":60})
    }

    fn parse(value: Value) -> Result<Config> {
        Config::parse(&serde_json::to_vec(&value).unwrap())
    }

    #[test]
    fn same_config_and_endpoint_are_accepted_and_normalized() {
        let config = parse(base()).unwrap();
        assert_eq!(config.seconds, 60);
        assert_eq!(config.upload_url, "https://receiver.example");
        assert_eq!(
            config.endpoint().unwrap(),
            Endpoint {
                host: "receiver.example".into(),
                port: 443,
                path: String::new()
            }
        );
        let endpoint = Endpoint::parse("https://8796-488ac51f-f652-43bb-85aa-736a7405f72a.vm-ports.colewinstanley.com:8796/prefix/").unwrap();
        assert_eq!(endpoint.port, 8796);
        assert_eq!(endpoint.path, "/prefix");
    }

    #[test]
    fn bounds_count_utf8_bytes_and_accept_valid_wifi_credentials() {
        for ssid in ["x".repeat(32), "é".repeat(16)] {
            let mut value = base();
            value["wifi_ssid"] = json!(ssid);
            assert!(parse(value).is_ok());
        }
        for password in [
            String::new(),
            "x".repeat(8),
            "x".repeat(63),
            "Ab0123cd".repeat(8),
        ] {
            let mut value = base();
            value["wifi_password"] = json!(password);
            assert!(parse(value).is_ok());
        }
        for ssid in [String::new(), "x".repeat(33), "é".repeat(17)] {
            let mut value = base();
            value["wifi_ssid"] = json!(ssid);
            assert!(parse(value).is_err());
        }
        for password in ["x".repeat(7), "g".repeat(64), "0".repeat(65)] {
            let mut value = base();
            value["wifi_password"] = json!(password);
            assert!(parse(value).is_err());
        }
    }

    #[test]
    fn rejects_malformed_unknown_wrong_types_and_oversized_files_without_secrets() {
        let duplicate = serde_json::to_string(&base()).unwrap();
        let duplicate = format!("{},\"seconds\":60}}", duplicate.trim_end_matches('}'));
        assert!(Config::parse(duplicate.as_bytes()).is_err());
        for text in [
            b"".as_slice(),
            b"{}",
            b"null",
            b"[]",
            b"{",
            b"{}\0",
            b"{} {}",
            b"\xff",
        ] {
            assert!(Config::parse(text).is_err());
        }
        assert!(Config::parse(&vec![b' '; CONFIG_MAX_BYTES + 1]).is_err());
        let mut unknown = base();
        unknown["unexpected"] = json!(true);
        assert!(parse(unknown).is_err());
        for seconds in [
            json!(0),
            json!(301),
            json!(-1),
            json!(1.5),
            json!(true),
            json!("a-private-upload-password-with-entropy"),
        ] {
            let mut value = base();
            value["seconds"] = seconds;
            let message = parse(value).err().unwrap().to_string();
            assert!(!message.contains("a-private-upload-password-with-entropy"));
        }
        for field in [
            "wifi_ssid",
            "wifi_password",
            "upload_url",
            "upload_password",
            "seconds",
        ] {
            let mut value = base();
            value.as_object_mut().unwrap().remove(field);
            assert!(parse(value).is_err());
        }
    }

    #[test]
    fn rejects_header_injection_and_invalid_endpoint_authorities() {
        for field in ["wifi_ssid", "wifi_password", "upload_password"] {
            for control in ['\r', '\n', '\0', '\t'] {
                let mut value = base();
                value[field] = json!(format!(
                    "prefix-{control}-private-value-that-is-long-enough"
                ));
                assert!(parse(value).is_err());
            }
        }
        for url in [
            "http://receiver.example",
            "https://",
            "https://evil@receiver.example",
            "https://receiver.example?x",
            "https://receiver.example#x",
            "https://receiver.example/hello world",
            "https://receiver.example\r\nx:y",
            "https://receiver.example\\evil",
            "https://receiver.example:",
            "https://receiver.example:0",
            "https://receiver.example:65536",
            "https://receiver.example:443:80",
            "https://-bad.example",
            "https://bad-.example",
            "https://bad..example",
            "https://réceiver.example",
            "https://[::1]",
        ] {
            assert!(Endpoint::parse(url).is_err(), "unexpectedly accepted URL");
        }
    }

    #[test]
    fn duration_and_upload_password_boundaries_are_enforced() {
        for password in ["x ".repeat(20), "é".repeat(24)] {
            let mut value = base();
            value["upload_password"] = json!(password);
            assert!(parse(value).is_err());
        }
        for seconds in [1, 300] {
            let mut value = base();
            value["seconds"] = json!(seconds);
            assert!(parse(value).is_ok());
        }
        for length in [24, 128] {
            let mut value = base();
            value["upload_password"] = json!("x".repeat(length));
            assert!(parse(value).is_ok());
        }
        for length in [0, 23, 129] {
            let mut value = base();
            value["upload_password"] = json!("x".repeat(length));
            assert!(parse(value).is_err());
        }
    }

    #[test]
    fn read_checks_real_file_length_and_reports_missing_config() {
        let nonce = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path =
            std::env::temp_dir().join(format!("array-config-{}-{nonce}", std::process::id()));
        struct RemoveFile(std::path::PathBuf);
        impl Drop for RemoveFile {
            fn drop(&mut self) {
                let _ = std::fs::remove_file(&self.0);
            }
        }
        let _cleanup = RemoveFile(path.clone());
        assert!(Config::read(&path).is_err());
        std::fs::write(&path, serde_json::to_vec(&base()).unwrap()).unwrap();
        assert_eq!(Config::read(&path).unwrap().seconds, 60);
        std::fs::write(&path, vec![b' '; CONFIG_MAX_BYTES + 1]).unwrap();
        assert!(Config::read(&path).is_err());
    }
}
