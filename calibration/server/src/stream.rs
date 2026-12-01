//! A device's live audio: a rolling buffer of decoded frames per capture
//! epoch, with explicit gaps, wall-clock mapping and level meters.

use pacal_core::timebase::TimeBase;
use pacal_proto::packet::{Packet, FLAG_CLIPPED};
use pacal_proto::CHANNELS;
use serde::Serialize;
use std::collections::VecDeque;

/// Seconds of audio kept in memory per stream.
pub const KEEP_SECONDS: u64 = 90;

pub struct Stream {
    pub boot_id: u32,
    pub epoch: u32,
    pub rate: u32,
    /// Frame index of `buf[0]`.
    pub base_frame: u64,
    pub buf: VecDeque<i16>,
    /// Zero-filled [start, end) frame ranges (device ring overflow).
    pub gaps: Vec<(u64, u64)>,
    pub tb_device: TimeBase,
    pub tb_server: TimeBase,
    pub end_frame: u64,
    pub last_rx_us: f64,
    pub levels_dbfs: [f64; CHANNELS],
    pub peak_dbfs: [f64; CHANNELS],
    pub clipped_packets: u64,
    pub dropped_frames: u32,
    pub dma_overflows: u32,
    pub packets: u64,
    pub wire_bytes: u64,
    pub raw_bytes: u64,
    pub synced: bool,
}

#[derive(Serialize, Clone, Debug)]
pub struct StreamStatus {
    pub online: bool,
    pub label: String,
    pub age_ms: f64,
    pub boot_id: u32,
    pub epoch: u32,
    pub rate: u32,
    pub synced: bool,
    pub levels_dbfs: [f64; CHANNELS],
    pub peak_dbfs: [f64; CHANNELS],
    pub dropped_frames: u32,
    pub dma_overflows: u32,
    pub clipped_packets: u64,
    pub compression: f64,
    pub kbps: f64,
    pub clock_ppm: f64,
    pub seconds: f64,
}

impl Stream {
    pub fn new(boot_id: u32, epoch: u32, rate: u32, first_frame: u64) -> Self {
        Self {
            boot_id,
            epoch,
            rate,
            base_frame: first_frame,
            buf: VecDeque::new(),
            gaps: Vec::new(),
            tb_device: TimeBase::new(rate as f64, true),
            tb_server: TimeBase::new(rate as f64, false),
            end_frame: first_frame,
            last_rx_us: 0.0,
            levels_dbfs: [f64::NEG_INFINITY; CHANNELS],
            peak_dbfs: [f64::NEG_INFINITY; CHANNELS],
            clipped_packets: 0,
            dropped_frames: 0,
            dma_overflows: 0,
            packets: 0,
            wire_bytes: 0,
            raw_bytes: 0,
            synced: false,
        }
    }

    /// Append a packet. Out-of-order or duplicate packets (retries) are
    /// ignored; forward gaps are zero-filled and recorded.
    pub fn push(&mut self, p: &Packet, wire_len: usize, rx_us: f64) -> bool {
        let h = &p.header;
        if h.first_frame < self.end_frame {
            return false; // duplicate (retry) or reordered
        }
        if h.first_frame > self.end_frame {
            let gap = h.first_frame - self.end_frame;
            if gap > self.rate as u64 * KEEP_SECONDS {
                self.buf.clear();
                self.gaps.clear();
            } else {
                self.gaps.push((self.end_frame, h.first_frame));
                self.buf.extend(std::iter::repeat(0i16).take(gap as usize * CHANNELS));
            }
            self.end_frame = h.first_frame;
        }
        if self.buf.is_empty() {
            self.base_frame = h.first_frame;
        }
        self.buf.extend(p.samples.iter().copied());
        self.end_frame = h.first_frame + h.frames as u64;
        let max = (self.rate as u64 * KEEP_SECONDS) as usize * CHANNELS;
        if self.buf.len() > max {
            let drop = (self.buf.len() - max) / CHANNELS * CHANNELS;
            self.buf.drain(..drop);
            self.base_frame += (drop / CHANNELS) as u64;
            let base = self.base_frame;
            self.gaps.retain(|g| g.1 > base);
        }
        if h.synced() && h.unix_us > 0 {
            self.tb_device.add(self.end_frame, h.unix_us as f64);
            self.synced = true;
        }
        self.tb_server.add(self.end_frame, rx_us);
        self.last_rx_us = rx_us;
        self.dropped_frames = h.dropped_frames;
        self.dma_overflows = h.dma_overflows;
        self.packets += 1;
        self.wire_bytes += wire_len as u64;
        self.raw_bytes += (h.frames as u64) * CHANNELS as u64 * 2;
        if h.flags & FLAG_CLIPPED != 0 {
            self.clipped_packets += 1;
        }
        // Level meters (AC RMS and peak per channel of this packet).
        let n = h.frames as usize;
        if n > 0 {
            for c in 0..CHANNELS {
                let mut sum = 0.0;
                let mut sq = 0.0;
                let mut pk: f64 = 0.0;
                for f in 0..n {
                    let v = p.samples[f * CHANNELS + c] as f64;
                    sum += v;
                    sq += v * v;
                    pk = pk.max(v.abs());
                }
                let mean = sum / n as f64;
                let var = (sq / n as f64 - mean * mean).max(1e-6);
                self.levels_dbfs[c] = 10.0 * (var / (32768.0 * 32768.0)).log10();
                self.peak_dbfs[c] = 20.0 * (pk.max(1.0) / 32768.0).log10();
            }
        }
        true
    }

    fn tb(&self) -> &TimeBase {
        if self.synced && self.tb_device.ready() {
            &self.tb_device
        } else {
            &self.tb_server
        }
    }

    pub fn us_to_frame(&self, us: f64) -> Option<f64> {
        let tb = self.tb();
        tb.ready().then(|| tb.us_to_frame(us))
    }
    pub fn frame_to_us(&self, f: f64) -> Option<f64> {
        let tb = self.tb();
        tb.ready().then(|| tb.frame_to_us(f))
    }

    /// Copy frames [f0, f1) as per-channel f64 vectors; None if not (yet) in
    /// the buffer. The bool says whether a gap overlaps the window.
    pub fn window(&self, f0: u64, f1: u64) -> Option<(Vec<Vec<f64>>, bool)> {
        if f0 < self.base_frame || f1 > self.end_frame || f1 <= f0 {
            return None;
        }
        let n = (f1 - f0) as usize;
        let off = (f0 - self.base_frame) as usize;
        let mut out = vec![Vec::with_capacity(n); CHANNELS];
        for f in 0..n {
            for (c, ch) in out.iter_mut().enumerate() {
                ch.push(self.buf[(off + f) * CHANNELS + c] as f64);
            }
        }
        let gap = self.gaps.iter().any(|g| g.0 < f1 && g.1 > f0);
        Some((out, gap))
    }

    pub fn status(&self, label: &str, now_us: f64) -> StreamStatus {
        let age = (now_us - self.last_rx_us) / 1000.0;
        let secs = (self.end_frame - self.base_frame) as f64 / self.rate as f64;
        StreamStatus {
            online: age < 5000.0,
            label: label.into(),
            age_ms: age,
            boot_id: self.boot_id,
            epoch: self.epoch,
            rate: self.rate,
            synced: self.synced,
            levels_dbfs: self.levels_dbfs,
            peak_dbfs: self.peak_dbfs,
            dropped_frames: self.dropped_frames,
            dma_overflows: self.dma_overflows,
            clipped_packets: self.clipped_packets,
            compression: if self.wire_bytes > 0 { self.raw_bytes as f64 / self.wire_bytes as f64 } else { 0.0 },
            kbps: if self.raw_bytes > 0 { self.wire_bytes as f64 * 8.0 / 1000.0 / (self.raw_bytes as f64 / (16.0 * self.rate as f64)) } else { 0.0 },
            clock_ppm: if self.synced { self.tb_device.rate_ppm() } else { 0.0 },
            seconds: secs,
        }
    }
}
