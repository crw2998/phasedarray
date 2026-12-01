//! Host-testable logic of the streaming firmware (`firmware/rust-stream`).
//!
//! * [`console`]: the USB-serial provisioning commands.
//! * [`ring`]: index bookkeeping for the PSRAM slot ring between the capture
//!   task (producer) and the uploader (consumer, sends batches and releases
//!   them only after the server acknowledged).
//! * [`packetizer`]: 48 kHz DMA frames -> halfband -> 100 ms packets with
//!   frame counter, timer/SNTP stamps and gap flags.

pub mod console;
pub mod packetizer;
pub mod ring;
