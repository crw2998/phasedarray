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
    /// Packet age of the latest accepted packet, ms: server receive time minus
    /// the device wall clock at its last frame (`unix_us`, FLAG_SYNCED); for
    /// an unsynced device, receive time minus `timer_us` relative to the
    /// smallest such difference seen in this epoch (`.1` false).
    pub last_age_ms: Option<(f64, bool)>,
    min_rx_minus_timer_us: f64,
    /// Level meter accumulated since the last `take_meter` (sum, sum of
    /// squares, peak per channel; frames).
    meter_sum: [f64; CHANNELS],
    meter_sq: [f64; CHANNELS],
    meter_pk: [f64; CHANNELS],
    meter_n: u64,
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
            last_age_ms: None,
            min_rx_minus_timer_us: f64::INFINITY,
            meter_sum: [0.0; CHANNELS],
            meter_sq: [0.0; CHANNELS],
            meter_pk: [0.0; CHANNELS],
            meter_n: 0,
        }
    }

    /// Append a packet. Packets the stream already holds (a retried POST, a
    /// resend after a WebSocket reconnect) are ignored, and a packet that
    /// overlaps the end only adds its new frames, so feeding the same packets
    /// again never changes the stream. Forward gaps are zero-filled and
    /// recorded. Returns whether new frames were added.
    pub fn push(&mut self, p: &Packet, wire_len: usize, rx_us: f64) -> bool {
        let h = &p.header;
        let pkt_end = h.first_frame + h.frames as u64;
        if pkt_end <= self.end_frame || h.frames == 0 {
            return false; // duplicate (retry), reordered, or empty
        }
        // Frames of this packet already held (partial overlap with the end).
        let skip = self.end_frame.saturating_sub(h.first_frame) as usize;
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
            self.base_frame = h.first_frame + skip as u64;
        }
        let new = &p.samples[skip * CHANNELS..];
        self.buf.extend(new.iter().copied());
        self.end_frame = pkt_end;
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
            self.last_age_ms = Some(((rx_us - h.unix_us as f64) / 1000.0, true));
        } else {
            let d = rx_us - h.timer_us as f64;
            self.min_rx_minus_timer_us = self.min_rx_minus_timer_us.min(d);
            self.last_age_ms = Some(((d - self.min_rx_minus_timer_us) / 1000.0, false));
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
        // Level meters (AC RMS and peak per channel of this packet's new
        // frames), and the accumulator for the fast `levels` push.
        let n = new.len() / CHANNELS;
        if n > 0 {
            for c in 0..CHANNELS {
                let mut sum = 0.0;
                let mut sq = 0.0;
                let mut pk: f64 = 0.0;
                for f in 0..n {
                    let v = new[f * CHANNELS + c] as f64;
                    sum += v;
                    sq += v * v;
                    pk = pk.max(v.abs());
                }
                let (lv, pkd) = meter_db(sum, sq, pk, n as u64);
                self.levels_dbfs[c] = lv;
                self.peak_dbfs[c] = pkd;
                self.meter_sum[c] += sum;
                self.meter_sq[c] += sq;
                self.meter_pk[c] = self.meter_pk[c].max(pk);
            }
            self.meter_n += n as u64;
        }
        true
    }

    /// Levels (AC RMS dBFS) and peaks (dBFS) per channel over all frames
    /// added since the last call; None if none were.
    pub fn take_meter(&mut self) -> Option<([f64; CHANNELS], [f64; CHANNELS])> {
        if self.meter_n == 0 {
            return None;
        }
        let mut lv = [0.0; CHANNELS];
        let mut pk = [0.0; CHANNELS];
        for c in 0..CHANNELS {
            (lv[c], pk[c]) = meter_db(self.meter_sum[c], self.meter_sq[c], self.meter_pk[c], self.meter_n);
        }
        self.meter_sum = [0.0; CHANNELS];
        self.meter_sq = [0.0; CHANNELS];
        self.meter_pk = [0.0; CHANNELS];
        self.meter_n = 0;
        Some((lv, pk))
    }

    /// Server time minus the device time of the newest frame, ms (packet
    /// age of the stream's end as of `now_us`); None before SNTP.
    pub fn audio_age_ms(&self, now_us: f64) -> Option<f64> {
        let tb = &self.tb_device;
        (self.synced && tb.ready()).then(|| (now_us - tb.frame_to_us(self.end_frame as f64)) / 1000.0)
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

/// AC RMS level and peak in dBFS from a channel's sum, sum of squares and
/// largest magnitude over `n` frames.
fn meter_db(sum: f64, sq: f64, pk: f64, n: u64) -> (f64, f64) {
    let n = n as f64;
    let mean = sum / n;
    let var = (sq / n - mean * mean).max(1e-6);
    (10.0 * (var / (32768.0 * 32768.0)).log10(), 20.0 * (pk.max(1.0) / 32768.0).log10())
}

#[cfg(test)]
mod tests {
    use super::*;
    use pacal_proto::packet::{PacketHeader, FLAG_SYNCED};

    fn pkt(first: u64, frames: u32, unix_us: i64) -> Packet {
        let samples = (0..frames as u64 * CHANNELS as u64).map(|i| ((first * CHANNELS as u64 + i) % 2000) as i16 - 1000).collect();
        Packet { header: PacketHeader { flags: FLAG_SYNCED, channels: CHANNELS as u8, sample_rate: 24_000, frames, first_frame: first, unix_us, ..Default::default() }, samples }
    }

    #[test]
    fn duplicates_and_overlaps_are_idempotent() {
        let t0 = 1.7e15;
        let us = |f: u64| (t0 + f as f64 / 24_000.0 * 1e6) as i64;
        let mut a = Stream::new(1, 0, 24_000, 0);
        let mut b = Stream::new(1, 0, 24_000, 0);
        for k in 0..20u64 {
            assert!(a.push(&pkt(k * 480, 480, us(k * 480 + 480)), 100, t0 + 1e5));
        }
        // b: the same packets, each sent twice, plus a resend of the last 5 after a "reconnect"
        // and one packet straddling the end (different packetization).
        for k in 0..18u64 {
            let p = pkt(k * 480, 480, us(k * 480 + 480));
            assert!(b.push(&p, 100, t0 + 1e5));
            assert!(!b.push(&p, 100, t0 + 2e5));
        }
        for k in 13..18u64 {
            assert!(!b.push(&pkt(k * 480, 480, us(k * 480 + 480)), 100, t0 + 3e5));
        }
        let straddle = pkt(17 * 480 + 100, 480, us(18 * 480 + 100));
        assert!(b.push(&straddle, 100, t0 + 3e5));
        assert!(b.push(&pkt(18 * 480 + 100, 380, us(19 * 480)), 100, t0 + 3e5));
        assert!(b.push(&pkt(19 * 480, 480, us(20 * 480)), 100, t0 + 3e5));
        assert_eq!(a.end_frame, b.end_frame);
        assert_eq!(a.base_frame, b.base_frame);
        assert_eq!(a.buf, b.buf);
        assert!(b.gaps.is_empty());
        assert_eq!(b.packets, 21);
        // Packet age from the device clock; the meter accumulates until taken.
        let (age, synced) = a.last_age_ms.unwrap();
        assert!(synced && (age - (1e5 / 1000.0 - (us(9600) as f64 - t0) / 1000.0)).abs() < 1e-6, "{age}");
        let (lv, pk) = a.take_meter().unwrap();
        assert!(lv.iter().all(|v| v.is_finite()) && pk.iter().all(|&v| v <= 0.0));
        assert!(a.take_meter().is_none());
    }
}
