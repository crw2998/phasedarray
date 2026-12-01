//! Upload format shared by the phased-array firmware (`firmware/rust-stream`),
//! the calibration server and the simulator.
//!
//! One HTTPS `POST /api/ingest` body is a concatenation of [`packet`]s. Each
//! packet carries ~100 ms of interleaved 8-channel audio with a monotonic frame
//! counter, device timer and wall-clock stamps, and gap/overflow markers. The
//! payload is either raw little-endian `i16` or the [`codec`] (FLAC-style fixed
//! prediction + Rice coding, lossless). The firmware halves the PDM rate with
//! the [`halfband`] decimator before encoding; the simulator uses the same code
//! so that the end-to-end tests exercise the exact firmware signal path.
//!
//! Everything here is plain `std` Rust with no dependencies so that it builds
//! unchanged for `xtensa-esp32s3-espidf` and for the host.

pub mod codec;
pub mod crc32;
pub mod halfband;
pub mod packet;

pub use packet::{Packet, PacketError, PacketHeader};

/// Channels in a stream: ports 1A, 1B, 2A, 2B, 3A, 3B, 4A, 4B in that order.
pub const CHANNELS: usize = 8;
/// Port labels in stream channel order (bit order of the firmware port mask).
pub const PORT_LABELS: [&str; CHANNELS] = ["1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B"];
/// PDM capture rate of `native_pdm.c`.
pub const CAPTURE_RATE_HZ: u32 = 48_000;
