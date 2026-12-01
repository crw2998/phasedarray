//! 48 kHz interleaved DMA frames -> (optional halfband /2) -> packets of
//! [`PACKET_MS`] with the pacal-proto header.
//!
//! Timing metadata per packet: `first_frame` (monotonic within the capture
//! epoch, at the output rate), `timer_us` (esp_timer when the DMA read that
//! completed the packet returned) and `unix_us` (SNTP wall clock at the same
//! instant, flagged SYNCED when valid). Gaps (ring full) are marked by
//! `FLAG_GAP_BEFORE` on the next stored packet and the cumulative
//! `dropped_frames`; a capture restart after a DMA overflow starts a new
//! epoch with `FLAG_EPOCH_START`.

use pacal_proto::halfband::Decimator;
use pacal_proto::packet::{self, PacketHeader, FLAG_CLIPPED, FLAG_EPOCH_START, FLAG_GAP_BEFORE, FLAG_SYNCED};
use pacal_proto::{CAPTURE_RATE_HZ, CHANNELS};

pub const PACKET_MS: u32 = 100;

pub struct Packetizer {
    decim: Option<Decimator>,
    pending: Vec<i16>,
    pub rate: u32,
    pub boot_id: u32,
    pub epoch: u32,
    next_frame: u64,
    flags_next: u8,
    pub dropped_frames: u32,
    pub dma_overflows: u32,
    frames_per_packet: usize,
    payload: Vec<u8>,
    scratch: Vec<i32>,
}

/// Stamps taken right after the DMA read that delivered the latest frames.
#[derive(Clone, Copy, Debug, Default)]
pub struct Stamp {
    pub timer_us: u64,
    pub unix_us: Option<i64>,
}

impl Packetizer {
    /// `decim`: 2 for 24 kHz output, 1 for 48 kHz.
    pub fn new(boot_id: u32, decim: u8) -> Self {
        let rate = CAPTURE_RATE_HZ / decim.max(1) as u32;
        let fpp = (rate * PACKET_MS / 1000) as usize;
        Self {
            decim: if decim == 2 { Some(Decimator::new()) } else { None },
            pending: Vec::with_capacity(fpp * CHANNELS * 2),
            rate,
            boot_id,
            epoch: 0,
            next_frame: 0,
            flags_next: FLAG_EPOCH_START,
            dropped_frames: 0,
            dma_overflows: 0,
            frames_per_packet: fpp,
            payload: Vec::with_capacity(fpp * CHANNELS * 2 + 64),
            scratch: Vec::with_capacity(fpp),
        }
    }

    pub fn frames_per_packet(&self) -> usize {
        self.frames_per_packet
    }

    /// Start a new capture epoch (after (re)starting the PDM driver).
    pub fn new_epoch(&mut self, after_overflow: bool) {
        if after_overflow {
            self.dma_overflows += 1;
        }
        if self.next_frame > 0 || after_overflow {
            self.epoch += 1;
        }
        self.next_frame = 0;
        self.pending.clear();
        self.dropped_frames = 0;
        self.flags_next = FLAG_EPOCH_START;
        if let Some(d) = self.decim.as_mut() {
            *d = Decimator::new();
        }
    }

    /// Feed 48 kHz frames; `emit` is called with each finished packet's bytes
    /// and must return false if it could not store it (ring full).
    pub fn feed(&mut self, frames48: &[i16], stamp: Stamp, mut emit: impl FnMut(&[u8]) -> bool) {
        match self.decim.as_mut() {
            Some(d) => {
                d.process(frames48, &mut self.pending);
            }
            None => self.pending.extend_from_slice(frames48),
        }
        let n = self.frames_per_packet * CHANNELS;
        while self.pending.len() >= n {
            let mut out = Vec::with_capacity(n * 2 / 3 + 64);
            let samples = &self.pending[..n];
            let clipped = samples.iter().any(|&s| s == i16::MAX || s == i16::MIN);
            let mut flags = self.flags_next;
            if stamp.unix_us.is_some() {
                flags |= FLAG_SYNCED;
            }
            if clipped {
                flags |= FLAG_CLIPPED;
            }
            let h = PacketHeader {
                flags,
                sample_rate: self.rate,
                boot_id: self.boot_id,
                epoch: self.epoch,
                first_frame: self.next_frame,
                timer_us: stamp.timer_us,
                unix_us: stamp.unix_us.unwrap_or(0),
                dropped_frames: self.dropped_frames,
                dma_overflows: self.dma_overflows,
                ..Default::default()
            };
            packet::build(&h, samples, &mut out, &mut self.payload, &mut self.scratch);
            self.pending.drain(..n);
            self.next_frame += self.frames_per_packet as u64;
            if emit(&out) {
                self.flags_next = 0;
            } else {
                self.dropped_frames = self.dropped_frames.saturating_add(self.frames_per_packet as u32);
                self.flags_next |= FLAG_GAP_BEFORE;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frames(n: usize, t0: usize) -> Vec<i16> {
        let mut v = Vec::with_capacity(n * CHANNELS);
        for f in 0..n {
            for c in 0..CHANNELS {
                v.push((((f + t0) as f64 * 0.05 + c as f64).sin() * 1000.0) as i16);
            }
        }
        v
    }

    #[test]
    fn packets_have_counters_stamps_and_gaps() {
        let mut p = Packetizer::new(0xabcd, 2);
        assert_eq!(p.rate, 24_000);
        assert_eq!(p.frames_per_packet(), 2400);
        let mut out: Vec<Vec<u8>> = Vec::new();
        let mut accept = true;
        for k in 0..200usize {
            // 128-frame DMA reads, as native_pdm_read returns them.
            let st = Stamp { timer_us: 1000 + k as u64, unix_us: if k > 40 { Some(1_700_000_000_000_000 + k as i64) } else { None } };
            if k == 60 {
                accept = false;
            }
            if k == 80 {
                accept = true;
            }
            p.feed(&frames(128, k * 128), st, |b| {
                if accept {
                    out.push(b.to_vec());
                }
                accept
            });
        }
        let pk: Vec<_> = out.iter().map(|b| pacal_proto::packet::parse(b).unwrap().0).collect();
        assert!(pk[0].header.flags & FLAG_EPOCH_START != 0);
        assert!(pk[0].header.flags & FLAG_SYNCED == 0);
        assert_eq!(pk[0].header.first_frame, 0);
        assert_eq!(pk[1].header.first_frame, 4800); // 2400 was refused
        // A packet was refused while the ring was "full": the next one has a gap.
        let gap = pk.iter().find(|p| p.header.flags & FLAG_GAP_BEFORE != 0).expect("gap flagged");
        assert!(gap.header.dropped_frames >= 2400);
        assert!(gap.header.flags & FLAG_SYNCED != 0);
        for w in pk.windows(2) {
            assert!(w[1].header.first_frame >= w[0].header.first_frame + 2400);
        }
        p.new_epoch(true);
        p.feed(&frames(6000, 0), Stamp::default(), |b| {
            out.push(b.to_vec());
            true
        });
        let last = pacal_proto::packet::parse(out.last().unwrap()).unwrap().0;
        assert_eq!(last.header.epoch, 1);
        assert_eq!(last.header.dma_overflows, 1);
    }

    #[test]
    fn full_rate_mode() {
        let mut p = Packetizer::new(1, 1);
        let mut n = 0;
        p.feed(&frames(4800, 0), Stamp::default(), |b| {
            let pk = pacal_proto::packet::parse(b).unwrap().0;
            assert_eq!(pk.header.sample_rate, 48_000);
            assert_eq!(pk.header.frames, 4800);
            n += 1;
            true
        });
        assert_eq!(n, 1);
    }
}
