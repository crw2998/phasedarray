//! Host-testable logic of the streaming firmware (`firmware/rust-stream`).
//!
//! * [`console`]: the USB-serial provisioning commands.
//! * [`ring`]: index bookkeeping for the PSRAM slot ring between the capture
//!   task (producer) and the uploader (consumer, sends batches and releases
//!   them only after the server acknowledged).
//! * [`packetizer`]: 48 kHz DMA frames -> halfband -> 100 ms packets with
//!   frame counter, timer/SNTP stamps and gap flags.
//! * [`blockq`]: index logic of the lock-free queue between the capture
//!   reader and the processing thread.
//! * [`uplink`]: isolating packets the server rejects; the device framing
//!   test (short epochs, batched bodies, `parse_all`).
//! * [`telemetry`]: recent-events ring and JSON writer for the status posts.
//! * [`cc`]: CC supply-sense statistics; the median-based in-capture check.
//! * [`remote`]: start/stop commands from the server in the telemetry response.
//! * [`bmp388`]: BMP388 calibration and floating-point compensation.
//! * [`fastenc`]: the device's Rice encoder (byte-identical to pacal-proto's).

pub mod blockq;
pub mod bmp388;
pub mod cc;
pub mod console;
pub mod fastenc;
pub mod packetizer;
pub mod remote;
pub mod ring;
pub mod telemetry;
pub mod uplink;
