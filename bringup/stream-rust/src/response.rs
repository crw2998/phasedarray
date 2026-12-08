//! The live upload uses an ESP-TLS socket directly. The receiver's response is
//! deliberately restricted to bounded, Content-Length-delimited HTTP JSON.
use anyhow::{bail, ensure, Context, Result};
use serde_json::Value;
use std::io::Read;

pub const MAX_HEADER_BYTES: usize = 8192;
pub const MAX_BODY_BYTES: usize = 2048;

pub struct HttpReply {
    pub status: u16,
    pub body: Value,
}

pub fn read_http_json(reader: &mut impl Read) -> Result<HttpReply> {
    let mut header = Vec::with_capacity(512);
    while !header.ends_with(b"\r\n\r\n") {
        ensure!(
            header.len() < MAX_HEADER_BYTES,
            "Receiver headers exceed limit"
        );
        let mut byte = [0];
        reader
            .read_exact(&mut byte)
            .context("Incomplete receiver headers")?;
        header.push(byte[0]);
    }
    let (status, length) = parse_headers(&header)?;
    let mut body = vec![0; length];
    reader
        .read_exact(&mut body)
        .context("Incomplete receiver JSON")?;
    let body = serde_json::from_slice(&body).context("Invalid receiver JSON")?;
    Ok(HttpReply { status, body })
}

fn parse_headers(header: &[u8]) -> Result<(u16, usize)> {
    let text = std::str::from_utf8(header).context("Non-UTF8 receiver headers")?;
    ensure!(text.ends_with("\r\n\r\n"), "Incomplete receiver headers");
    let mut lines = text[..text.len() - 4].split("\r\n");
    let status_line = lines.next().context("Missing HTTP status")?;
    ensure!(
        status_line.bytes().all(|b| (0x20..=0x7e).contains(&b)),
        "Invalid HTTP status line"
    );
    let mut parts = status_line.splitn(3, ' ');
    ensure!(
        matches!(parts.next(), Some("HTTP/1.1" | "HTTP/1.0")),
        "Invalid HTTP version"
    );
    let status = parts.next().context("Missing HTTP status code")?;
    ensure!(
        status.len() == 3 && status.bytes().all(|b| b.is_ascii_digit()),
        "Invalid HTTP status code"
    );
    let status: u16 = status.parse()?;
    ensure!(
        (200..=599).contains(&status),
        "Unsupported informational HTTP response"
    );
    let mut length = None;
    for line in lines {
        let (name, value) = line.split_once(':').context("Malformed receiver header")?;
        ensure!(
            !name.is_empty()
                && name
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"!#$%&'*+-.^_`|~".contains(&b)),
            "Invalid receiver header name"
        );
        ensure!(
            value
                .bytes()
                .all(|b| b == b'\t' || (0x20..=0x7e).contains(&b)),
            "Invalid receiver header value"
        );
        if name.eq_ignore_ascii_case("Transfer-Encoding") {
            bail!("Receiver transfer encoding is unsupported");
        }
        if name.eq_ignore_ascii_case("Content-Length") {
            ensure!(length.is_none(), "Duplicate receiver Content-Length");
            let value = value.trim_matches([' ', '\t']);
            ensure!(
                !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit()),
                "Invalid receiver Content-Length"
            );
            let size: usize = value.parse().context("Receiver Content-Length overflow")?;
            ensure!(size <= MAX_BODY_BYTES, "Receiver JSON exceeds limit");
            length = Some(size);
        }
    }
    Ok((status, length.context("Receiver Content-Length required")?))
}

/// Validate the upload acknowledgment without accepting floats, negative values,
/// truncated integer casts, or a different byte count.
pub fn upload_receipt(value: &Value, expected_bytes: u32) -> Result<(u32, u32)> {
    let bytes = value
        .get("bytes")
        .and_then(Value::as_u64)
        .context("Missing integer receipt bytes")?;
    let crc = value
        .get("crc32")
        .and_then(Value::as_u64)
        .context("Missing integer receipt CRC")?;
    ensure!(
        bytes == u64::from(expected_bytes),
        "Receiver byte count differs from capture"
    );
    ensure!(crc <= u64::from(u32::MAX), "Receiver CRC is out of range");
    Ok((expected_bytes, crc as u32))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{self, Cursor};

    fn response(headers: &str, body: &str) -> Vec<u8> {
        format!("HTTP/1.1 200 OK\r\n{headers}\r\n{body}").into_bytes()
    }

    #[test]
    fn accepts_fragmented_http_and_exact_integer_receipt() {
        struct Fragmented(Cursor<Vec<u8>>);
        impl Read for Fragmented {
            fn read(&mut self, data: &mut [u8]) -> io::Result<usize> {
                let count = data.len().min(3);
                self.0.read(&mut data[..count])
            }
        }
        let body = "{\"bytes\":768000,\"crc32\":4294967295}";
        let data = response(
            &format!("content-length: {}\r\nConnection: close\r\n", body.len()),
            body,
        );
        let reply = read_http_json(&mut Fragmented(Cursor::new(data))).unwrap();
        assert_eq!(reply.status, 200);
        assert_eq!(
            upload_receipt(&reply.body, 768000).unwrap(),
            (768000, u32::MAX)
        );
    }

    #[test]
    fn rejects_duplicate_missing_negative_and_oversized_lengths() {
        for headers in [
            "Content-Length: 2\r\nContent-Length: 2\r\n",
            "Connection: close\r\n",
            "Content-Length: -2\r\n",
            "Content-Length: +2\r\n",
            "Content-Length: 2049\r\n",
            "Content-Length: 184467440737095516160\r\n",
        ] {
            assert!(read_http_json(&mut Cursor::new(response(headers, "{}"))).is_err());
        }
    }

    #[test]
    fn rejects_transfer_encoding_and_truncated_responses() {
        for bytes in [
            response("Transfer-Encoding: chunked\r\nContent-Length: 2\r\n", "{}"),
            response("Content-Length: 4\r\n", "{}"),
            b"HTTP/1.1 200 OK\r\n".to_vec(),
            response("Content-Length: 2\r\n", "xx"),
        ] {
            assert!(read_http_json(&mut Cursor::new(bytes)).is_err());
        }
        assert!(read_http_json(&mut Cursor::new(vec![b'x'; MAX_HEADER_BYTES + 1])).is_err());
    }

    #[test]
    fn preserves_http_failure_status_without_treating_it_as_success() {
        let bytes = b"HTTP/1.0 422 Unprocessable Entity\r\nContent-Length: 2\r\n\r\n{}";
        assert_eq!(read_http_json(&mut Cursor::new(bytes)).unwrap().status, 422);
    }

    #[test]
    fn rejects_receipt_integer_and_size_errors() {
        for body in [
            serde_json::json!({"bytes":7,"crc32":9}),
            serde_json::json!({"bytes":8,"crc32":4294967296_u64}),
            serde_json::json!({"bytes":8,"crc32":-1}),
            serde_json::json!({"bytes":8,"crc32":9.0}),
            serde_json::json!({"bytes":8.0,"crc32":9}),
            serde_json::json!({"bytes":8}),
        ] {
            assert!(upload_receipt(&body, 8).is_err());
        }
    }
}
