//! Slot ring bookkeeping (indices only; the firmware keeps the slot bytes in
//! PSRAM). The capture task writes whole packets into free slots; the
//! uploader takes a batch from the tail, sends it without holding the lock
//! (those slots are not free, so the writer cannot touch them), and either
//! releases it (server acknowledged) or aborts (retry the same batch).
//! A full ring drops the *new* packet and counts it, so data already queued
//! is never overwritten and the server sees an explicit gap.

#[derive(Debug)]
pub struct RingState {
    pub nslots: usize,
    pub lens: Vec<u32>,
    head: usize,
    tail: usize,
    count: usize,
    inflight: usize,
    pub dropped_packets: u64,
    pub high_water: usize,
}

impl RingState {
    pub fn new(nslots: usize) -> Self {
        assert!(nslots >= 2);
        Self { nslots, lens: vec![0; nslots], head: 0, tail: 0, count: 0, inflight: 0, dropped_packets: 0, high_water: 0 }
    }

    pub fn len(&self) -> usize {
        self.count
    }
    pub fn is_empty(&self) -> bool {
        self.count == 0
    }

    /// Slot to write the next packet into, or None (full: packet dropped).
    pub fn reserve(&mut self) -> Option<usize> {
        if self.count == self.nslots {
            self.dropped_packets += 1;
            None
        } else {
            Some(self.head)
        }
    }

    /// Commit the packet written into the slot returned by `reserve`.
    pub fn commit(&mut self, slot: usize, len: u32) {
        debug_assert_eq!(slot, self.head);
        self.lens[slot] = len;
        self.head = (self.head + 1) % self.nslots;
        self.count += 1;
        self.high_water = self.high_water.max(self.count);
    }

    /// Take up to `max_slots` / `max_bytes` from the tail for sending.
    /// Returns (slot index, length) pairs; empty if nothing is queued or a
    /// batch is already in flight.
    pub fn take_batch(&mut self, max_slots: usize, max_bytes: usize) -> Vec<(usize, u32)> {
        if self.inflight > 0 {
            return Vec::new();
        }
        let mut v = Vec::new();
        let mut bytes = 0usize;
        while v.len() < max_slots && v.len() < self.count {
            let s = (self.tail + v.len()) % self.nslots;
            let l = self.lens[s];
            if !v.is_empty() && bytes + l as usize > max_bytes {
                break;
            }
            bytes += l as usize;
            v.push((s, l));
        }
        self.inflight = v.len();
        v
    }

    /// The in-flight batch was acknowledged: free its slots.
    pub fn release(&mut self) {
        self.tail = (self.tail + self.inflight) % self.nslots;
        self.count -= self.inflight;
        self.inflight = 0;
    }

    /// The in-flight batch failed: keep it queued for retry.
    pub fn abort(&mut self) {
        self.inflight = 0;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fifo_batches_and_overflow() {
        let mut r = RingState::new(4);
        for i in 0..4u32 {
            let s = r.reserve().unwrap();
            r.commit(s, 100 + i);
        }
        assert!(r.reserve().is_none());
        assert_eq!(r.dropped_packets, 1);
        let b = r.take_batch(3, 10_000);
        assert_eq!(b, vec![(0, 100), (1, 101), (2, 102)]);
        // In flight: writer still cannot overwrite (ring counts them).
        assert!(r.reserve().is_none());
        assert!(r.take_batch(3, 10_000).is_empty());
        r.abort();
        let b = r.take_batch(2, 10_000);
        assert_eq!(b, vec![(0, 100), (1, 101)]);
        r.release();
        assert_eq!(r.len(), 2);
        let s = r.reserve().unwrap();
        assert_eq!(s, 0);
        r.commit(s, 7);
        let b = r.take_batch(10, 10_000);
        assert_eq!(b, vec![(2, 102), (3, 103), (0, 7)]);
        r.release();
        assert!(r.is_empty());
        assert_eq!(r.high_water, 4);
    }

    #[test]
    fn byte_limit_keeps_at_least_one() {
        let mut r = RingState::new(8);
        for l in [5000u32, 5000, 5000] {
            let s = r.reserve().unwrap();
            r.commit(s, l);
        }
        assert_eq!(r.take_batch(8, 1000).len(), 1);
        r.abort();
        assert_eq!(r.take_batch(8, 10_000).len(), 2);
    }
}
