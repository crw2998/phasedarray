//! Uplink batch policy. A request body is the concatenation of whole ring
//! slots (one packet each), oldest first. A batch the server rejects as
//! malformed (HTTP 400/413/422: retrying the same bytes cannot succeed) is
//! split in halves until the offending packets are isolated; each one is
//! dropped (and counted) so a single bad packet can never wedge the ring.

pub struct Isolator {
    max_slots: usize,
    /// Packets at the ring tail implicated by a rejected batch.
    suspect: usize,
    /// Batch size while isolating (halved on every rejection).
    limit: usize,
}

impl Isolator {
    pub fn new(max_slots: usize) -> Self {
        Self { max_slots: max_slots.max(1), suspect: 0, limit: max_slots.max(1) }
    }

    /// Largest batch to take next.
    pub fn batch_limit(&self) -> usize {
        if self.suspect > 0 {
            self.limit.min(self.suspect).max(1)
        } else {
            self.max_slots
        }
    }

    pub fn isolating(&self) -> bool {
        self.suspect > 0
    }

    /// The server accepted the `n` packets just sent.
    pub fn accepted(&mut self, n: usize) {
        self.suspect = self.suspect.saturating_sub(n);
    }

    /// The server rejected the `n` packets just sent as malformed. Returns
    /// true when that was a single packet: drop it (release its slot). For a
    /// larger batch nothing is dropped; the next batches are halves of it.
    pub fn rejected(&mut self, n: usize) -> bool {
        if n <= 1 {
            self.suspect = self.suspect.saturating_sub(1);
            true
        } else {
            self.suspect = n;
            self.limit = n / 2;
            false
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::packetizer::{Packetizer, Stamp};
    use crate::ring::RingState;
    use pacal_proto::halfband::Decimator;
    use pacal_proto::packet::{parse_all, FLAG_EPOCH_START};
    use pacal_proto::CHANNELS;

    /// Same limits as firmware/rust-stream/src/uplink.rs.
    const MAX_SLOTS: usize = 16;
    const MAX_BYTES: usize = 640 * 1024;

    #[test]
    fn isolates_only_the_bad_packets() {
        for bad in [vec![], vec![0], vec![15], vec![10], vec![3, 4], vec![0, 7, 8, 15], (0..16).collect::<Vec<_>>()] {
            // 40 packets queued; ids in `bad` are rejected by the "server".
            let mut queue: std::collections::VecDeque<usize> = (0..40).collect();
            let mut iso = Isolator::new(MAX_SLOTS);
            let (mut accepted, mut dropped, mut requests) = (Vec::new(), Vec::new(), 0);
            while !queue.is_empty() {
                let n = iso.batch_limit().min(queue.len());
                let batch: Vec<usize> = queue.iter().take(n).cloned().collect();
                requests += 1;
                if batch.iter().any(|p| bad.contains(p)) {
                    if iso.rejected(n) {
                        dropped.push(queue.pop_front().unwrap());
                    }
                } else {
                    iso.accepted(n);
                    accepted.extend(queue.drain(..n));
                }
                assert!(requests < 200, "no progress for bad {bad:?}");
            }
            assert_eq!(dropped, bad, "dropped exactly the bad packets");
            let good: Vec<usize> = (0..40).filter(|p| !bad.contains(p)).collect();
            assert_eq!(accepted, good, "good packets in order");
            assert!(!iso.isolating());
            if bad.len() == 1 {
                assert!(requests <= 3 + 2 * 5, "bad {bad:?}: {requests} requests");
            }
        }
    }

    /// Device-like 48 kHz input: per-channel DC offsets (the halfband starts
    /// from zero history at every epoch, so each epoch begins with a step),
    /// noise, a full-scale channel and occasional clipping.
    fn input(frames: usize, t0: usize, seed: &mut u64) -> Vec<i16> {
        let mut v = Vec::with_capacity(frames * CHANNELS);
        for f in 0..frames {
            for c in 0..CHANNELS {
                *seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
                let noise = ((*seed >> 40) as i64 % 41 - 20) as f64;
                let t = (f + t0) as f64 / 48_000.0;
                let x = match c {
                    0 => i16::MIN as f64, // dead line: PDM all zeros
                    1 => -1200.0 + noise,
                    2 => 30_000.0 * (2.0 * std::f64::consts::PI * 3000.0 * t).sin() * 1.2, // clips
                    3 => 300.0 + noise + 2000.0 * (2.0 * std::f64::consts::PI * 700.0 * t).sin(),
                    // Quiet channels on large DC offsets: a big start-up step
                    // in an otherwise low-k partition.
                    4 => i16::MAX as f64,
                    5 => -20_000.0 + noise / 8.0,
                    6 => 9000.0 + noise / 4.0,
                    _ => -3000.0 + noise / 2.0,
                };
                v.push(x.round().clamp(-32768.0, 32767.0) as i16);
            }
        }
        v
    }

    /// What the device uploads when epochs are cut short (DMA or queue
    /// overflow) after N frames: reads of up to 128 frames into the
    /// packetizer, packets into ring slots, request bodies = concatenated
    /// batches. Every body must parse, and the samples must be the halfband
    /// output of the input, packet for packet.
    #[test]
    fn short_epochs_batched_bodies_parse() {
        for decim in [2u8, 1] {
            let mut pk = Packetizer::new(0x5eed, decim);
            let mut ring = RingState::new(100);
            let mut slots: Vec<Vec<u8>> = vec![Vec::new(); 100];
            let mut expected: Vec<(u32, u64, Vec<i16>)> = Vec::new();
            let mut seed = 1u64;
            let mut after_overflow = false;
            let cuts = [0usize, 1, 127, 128, 2399, 2400, 4799, 4800, 4801, 9600 + 128, 0, 12_000];
            for &n in &cuts {
                pk.new_epoch(after_overflow);
                after_overflow = true;
                let x = input(n, 0, &mut seed);
                // Reference: the halfband output of this epoch's input.
                let mut y = Vec::new();
                if decim == 2 {
                    Decimator::new().process(&x, &mut y);
                } else {
                    y = x.clone();
                }
                let fpp = pk.frames_per_packet();
                for p in 0..(y.len() / CHANNELS) / fpp {
                    expected.push((pk.epoch, (p * fpp) as u64, y[p * fpp * CHANNELS..(p + 1) * fpp * CHANNELS].to_vec()));
                }
                for chunk in x.chunks(128 * CHANNELS) {
                    pk.feed(chunk, Stamp { timer_us: 1, unix_us: Some(2) }, |b| {
                        let Some(s) = ring.reserve() else { return false };
                        slots[s] = b.to_vec();
                        ring.commit(s, b.len() as u32);
                        true
                    });
                }
            }
            pk.flush(|b| {
                let Some(s) = ring.reserve() else { return false };
                slots[s] = b.to_vec();
                ring.commit(s, b.len() as u32);
                true
            });
            let mut got = Vec::new();
            loop {
                let batch = ring.take_batch(MAX_SLOTS, MAX_BYTES);
                if batch.is_empty() {
                    break;
                }
                let mut body = Vec::new();
                for &(s, l) in &batch {
                    assert_eq!(slots[s].len(), l as usize);
                    body.extend_from_slice(&slots[s][..l as usize]);
                }
                let packets = parse_all(&body).unwrap_or_else(|e| panic!("decim {decim}: body of {} packets: {e}", batch.len()));
                assert_eq!(packets.len(), batch.len());
                got.extend(packets);
                ring.release();
            }
            assert_eq!(got.len(), expected.len(), "decim {decim}");
            let mut last_epoch = u32::MAX;
            for (p, (epoch, first, samples)) in got.iter().zip(&expected) {
                let h = &p.header;
                assert_eq!((h.epoch, h.first_frame), (*epoch, *first), "decim {decim}");
                assert_eq!(h.frames as usize, pk.frames_per_packet());
                assert_eq!(h.flags & FLAG_EPOCH_START != 0, h.epoch != last_epoch, "EPOCH_START on the first packet of each epoch");
                assert_eq!(&p.samples, samples, "decim {decim} epoch {epoch} frame {first}");
                last_epoch = h.epoch;
            }
            // Epochs with fewer frames than one packet produce nothing, but
            // still count: the overflow counter and epoch number advance.
            let last = &got.last().unwrap().header;
            assert_eq!(last.epoch as usize, cuts.len() - 1);
            assert_eq!(last.dma_overflows as usize, cuts.len() - 1);
        }
    }
}
