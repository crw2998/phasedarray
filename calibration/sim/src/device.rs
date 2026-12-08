//! Device emulator: the firmware's signal path after the PDM driver
//! (halfband 48 -> 24 kHz decimation, 100 ms packets by default or any length
//! with `with_packet_frames` (firmware 0.3.0: 20 ms), Rice coding, the
//! packet header with frame counter, timer and SNTP stamps), using the same
//! `pacal-proto` code the firmware links.

use pacal_proto::halfband::Decimator;
use pacal_proto::packet::{self, PacketHeader, FLAG_SYNCED};
use pacal_proto::CHANNELS;

use crate::synth::Rng;

/// Default packet length (100 ms at 24 kHz).
pub const PACKET_FRAMES: usize = 2400;

pub struct DeviceEmu {
    pub boot_id: u32,
    pub epoch: u32,
    /// Output (24 kHz) frames emitted so far.
    pub frames_out: u64,
    /// Input (48 kHz) frames consumed so far.
    pub frames_in: u64,
    decim: Decimator,
    pending: Vec<i16>,
    /// Wall-clock (unix us) of input frame 0, in true time.
    pub t0_unix_us: f64,
    /// True input sample rate (48 kHz * (1 + ppm)).
    pub true_rate_in: f64,
    pub synced: bool,
    /// Output frames per packet.
    pub packet_frames: usize,
    rng: Rng,
    scratch: (Vec<u8>, Vec<i32>),
}

impl DeviceEmu {
    pub fn new(boot_id: u32, t0_unix_us: f64, clock_ppm: f64, seed: u64) -> Self {
        Self {
            boot_id,
            epoch: 0,
            frames_out: 0,
            frames_in: 0,
            decim: Decimator::new(),
            pending: Vec::new(),
            t0_unix_us,
            true_rate_in: 48_000.0 * (1.0 + clock_ppm * 1e-6),
            synced: true,
            packet_frames: PACKET_FRAMES,
            rng: Rng(seed | 1),
            scratch: (Vec::new(), Vec::new()),
        }
    }

    /// Packets of `n` output frames (480 = 20 ms at 24 kHz).
    pub fn with_packet_frames(mut self, n: usize) -> Self {
        self.packet_frames = n.max(1);
        self
    }

    /// True time (unix us) of input frame `n`.
    pub fn time_of_input(&self, n: f64) -> f64 {
        self.t0_unix_us + n / self.true_rate_in * 1e6
    }
    /// Input frame at true time `us`.
    pub fn input_at(&self, us: f64) -> f64 {
        (us - self.t0_unix_us) * 1e-6 * self.true_rate_in
    }

    /// Feed interleaved 48 kHz frames; returns finished packets (bytes).
    pub fn feed(&mut self, frames48: &[i16]) -> Vec<Vec<u8>> {
        self.frames_in += (frames48.len() / CHANNELS) as u64;
        self.decim.process(frames48, &mut self.pending);
        let mut out = Vec::new();
        while self.pending.len() >= self.packet_frames * CHANNELS {
            let samples: Vec<i16> = self.pending.drain(..self.packet_frames * CHANNELS).collect();
            let first = self.frames_out;
            self.frames_out += self.packet_frames as u64;
            // The DMA read holding the last frame returns 0.3..3 ms after it was sampled.
            let last_in = (self.frames_out * 2) as f64;
            let latency = 300.0 + 2700.0 * self.rng.u();
            let t = self.time_of_input(last_in) + latency;
            let clipped = samples.iter().any(|&s| s == i16::MAX || s == i16::MIN);
            let h = PacketHeader {
                flags: if self.synced { FLAG_SYNCED } else { 0 } | if clipped { packet::FLAG_CLIPPED } else { 0 },
                sample_rate: 24_000,
                boot_id: self.boot_id,
                epoch: self.epoch,
                first_frame: first,
                timer_us: (t - self.t0_unix_us) as u64 + 5_000_000,
                unix_us: if self.synced { t as i64 } else { 0 },
                ..Default::default()
            };
            let mut bytes = Vec::new();
            packet::build(&h, &samples, &mut bytes, &mut self.scratch.0, &mut self.scratch.1);
            out.push(bytes);
        }
        out
    }
}
