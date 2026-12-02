//! Slot ring bookkeeping (indices only; the firmware keeps the slot bytes in
//! PSRAM). The capture task writes whole packets into free slots. A full ring
//! drops the *new* packet and counts it, so data already queued is never
//! overwritten and the server sees an explicit gap.
//!
//! Two ways to drain it:
//! * **HTTPS POST** (fallback): the uploader takes a batch from the tail and
//!   sends it without holding the lock (those slots are not free, so the
//!   writer cannot touch them). It then releases the batch (server
//!   acknowledged) or aborts it (retry the same batch).
//! * **WebSocket** (0.3.0): packets are sent one by one as soon as they are
//!   queued (`next_unsent` / `mark_sent`) and stay in the ring until the
//!   server acks them (`ack`: boot, epoch and end frame). After a reconnect
//!   `rewind` resends everything unacked; the server de-duplicates by frame
//!   index. `reject` drops one packet the server refused.

/// Per-slot packet identity and age.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct SlotMeta {
    pub epoch: u32,
    pub first_frame: u64,
    /// first_frame + frames.
    pub end_frame: u64,
    /// When the packet was queued (ms since boot), for `ring_age_ms`.
    pub born_ms: u64,
    /// Rejected by the server: skipped and freed, never resent.
    pub dropped: bool,
}

#[derive(Debug)]
pub struct RingState {
    pub nslots: usize,
    pub lens: Vec<u32>,
    meta: Vec<SlotMeta>,
    head: usize,
    tail: usize,
    count: usize,
    inflight: usize,
    /// WebSocket: entries from the tail already sent on this connection.
    sent: usize,
    pub dropped_packets: u64,
    pub high_water: usize,
}

impl RingState {
    pub fn new(nslots: usize) -> Self {
        assert!(nslots >= 2);
        Self {
            nslots,
            lens: vec![0; nslots],
            meta: vec![SlotMeta::default(); nslots],
            head: 0,
            tail: 0,
            count: 0,
            inflight: 0,
            sent: 0,
            dropped_packets: 0,
            high_water: 0,
        }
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
        self.commit_meta(slot, len, SlotMeta::default());
    }

    /// As `commit`, with the packet's identity (needed for WebSocket acks).
    pub fn commit_meta(&mut self, slot: usize, len: u32, meta: SlotMeta) {
        debug_assert_eq!(slot, self.head);
        self.lens[slot] = len;
        self.meta[slot] = meta;
        self.head = (self.head + 1) % self.nslots;
        self.count += 1;
        self.high_water = self.high_water.max(self.count);
    }

    fn slot_at(&self, i: usize) -> usize {
        (self.tail + i) % self.nslots
    }

    fn free(&mut self, n: usize) {
        let n = n.min(self.count);
        self.tail = (self.tail + n) % self.nslots;
        self.count -= n;
        self.sent = self.sent.saturating_sub(n);
        self.inflight = self.inflight.saturating_sub(n);
    }

    fn free_dropped_tail(&mut self) {
        while self.count > 0 && self.meta[self.tail].dropped && self.inflight == 0 {
            self.free(1);
        }
    }

    /// Take up to `max_slots` / `max_bytes` from the tail for sending.
    /// Returns (slot index, length) pairs; empty if nothing is queued or a
    /// batch is already in flight. Rejected (dropped) packets come back with
    /// length 0: send nothing for them.
    pub fn take_batch(&mut self, max_slots: usize, max_bytes: usize) -> Vec<(usize, u32)> {
        if self.inflight > 0 {
            return Vec::new();
        }
        let mut v = Vec::new();
        let mut bytes = 0usize;
        while v.len() < max_slots && v.len() < self.count {
            let s = self.slot_at(v.len());
            let l = if self.meta[s].dropped { 0 } else { self.lens[s] };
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
        let n = self.inflight;
        self.inflight = 0;
        self.free(n);
    }

    /// The in-flight batch failed: keep it queued for retry.
    pub fn abort(&mut self) {
        self.inflight = 0;
    }

    /// WebSocket: the next queued packet not yet sent on this connection
    /// (skipping rejected ones). Call `mark_sent` once it has been sent.
    pub fn next_unsent(&mut self) -> Option<(usize, u32)> {
        while self.sent < self.count {
            let s = self.slot_at(self.sent);
            if !self.meta[s].dropped {
                return Some((s, self.lens[s]));
            }
            self.sent += 1;
        }
        None
    }

    pub fn mark_sent(&mut self) {
        if self.sent < self.count {
            self.sent += 1;
        }
    }

    /// WebSocket: a new connection starts sending from the oldest unacked
    /// packet again.
    pub fn rewind(&mut self) {
        self.sent = 0;
    }

    /// WebSocket: the server holds everything of `epoch` up to `end_frame`.
    /// Frees through the newest queued packet of that epoch ending at or
    /// before `end_frame`, and everything queued before it (sent earlier on
    /// the connection that delivered it). Returns the number freed.
    pub fn ack(&mut self, epoch: u32, end_frame: u64) -> usize {
        let mut last = None;
        for i in 0..self.count {
            let m = &self.meta[self.slot_at(i)];
            if m.epoch == epoch && m.end_frame <= end_frame {
                last = Some(i);
            }
        }
        let n = last.map_or(0, |i| i + 1);
        self.free(n);
        self.free_dropped_tail();
        n
    }

    /// WebSocket: the server refused this packet; drop it (never resent).
    /// Returns whether it was queued.
    pub fn reject(&mut self, epoch: u32, first_frame: u64) -> bool {
        let found = (0..self.count).map(|i| self.slot_at(i)).find(|&s| {
            let m = &self.meta[s];
            m.epoch == epoch && m.first_frame == first_frame && !m.dropped
        });
        if let Some(s) = found {
            self.meta[s].dropped = true;
            self.free_dropped_tail();
        }
        found.is_some()
    }

    /// When the oldest queued packet was queued (ms since boot).
    pub fn oldest_born_ms(&self) -> Option<u64> {
        (self.count > 0).then(|| self.meta[self.tail].born_ms)
    }

    /// Packets sent on this connection but not yet acked (WebSocket).
    pub fn unacked_sent(&self) -> usize {
        self.sent
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn meta(epoch: u32, first: u64, born: u64) -> SlotMeta {
        SlotMeta { epoch, first_frame: first, end_frame: first + 480, born_ms: born, dropped: false }
    }

    fn push(r: &mut RingState, epoch: u32, first: u64) -> usize {
        let s = r.reserve().unwrap();
        r.commit_meta(s, 100, meta(epoch, first, first / 24));
        s
    }

    #[test]
    fn websocket_send_ack_and_resend() {
        let mut r = RingState::new(16);
        for k in 0..6u64 {
            push(&mut r, 0, k * 480);
        }
        // Send three, server acks the first two.
        for _ in 0..3 {
            assert!(r.next_unsent().is_some());
            r.mark_sent();
        }
        assert_eq!(r.unacked_sent(), 3);
        assert_eq!(r.ack(0, 960), 2);
        assert_eq!(r.len(), 4);
        assert_eq!(r.unacked_sent(), 1);
        assert_eq!(r.oldest_born_ms(), Some(960 / 24));
        // An ack that matches nothing (old epoch, or before the tail) frees nothing.
        assert_eq!(r.ack(7, 1_000_000), 0);
        assert_eq!(r.ack(0, 900), 0);
        // Connection lost: rewind and resend from the oldest unacked packet.
        r.rewind();
        let (s, l) = r.next_unsent().unwrap();
        assert_eq!((r.meta[s].first_frame, l), (960, 100));
        // The server already had up to 2400 from the old connection: frees
        // those even though they were not resent on this one.
        assert_eq!(r.ack(0, 2400), 3);
        assert_eq!(r.len(), 1);
        assert_eq!(r.unacked_sent(), 0);
        let (s, _) = r.next_unsent().unwrap();
        assert_eq!(r.meta[s].first_frame, 2400);
        r.mark_sent();
        assert!(r.next_unsent().is_none());
        assert_eq!(r.ack(0, 2880), 1);
        assert!(r.is_empty());
        assert_eq!(r.oldest_born_ms(), None);
    }

    #[test]
    fn websocket_ack_across_epochs_and_reject() {
        let mut r = RingState::new(16);
        push(&mut r, 3, 0);
        push(&mut r, 3, 480);
        push(&mut r, 4, 0); // overflow restart: new epoch
        push(&mut r, 4, 480);
        while r.next_unsent().is_some() {
            r.mark_sent();
        }
        // An ack for epoch 4 frees the epoch-3 packets sent before it too.
        assert_eq!(r.ack(4, 480), 3);
        assert_eq!(r.len(), 1);
        // Reject a queued packet: it is dropped and never resent.
        push(&mut r, 4, 960);
        push(&mut r, 4, 1440);
        assert!(r.reject(4, 960));
        assert!(!r.reject(4, 960));
        assert!(!r.reject(9, 0));
        r.rewind();
        let mut resent = Vec::new();
        while let Some((s, _)) = r.next_unsent() {
            resent.push(r.meta[s].first_frame);
            r.mark_sent();
        }
        assert_eq!(resent, vec![480, 1440]);
        // Acks may jump over the rejected packet.
        assert_eq!(r.ack(4, 1920), 3);
        assert!(r.is_empty());
        // A rejected packet at the tail is freed at once.
        push(&mut r, 5, 0);
        assert!(r.reject(5, 0));
        assert!(r.is_empty());
    }

    #[test]
    fn full_ring_drops_newest_and_post_batches_skip_rejected() {
        let mut r = RingState::new(4);
        for k in 0..4u64 {
            push(&mut r, 1, k * 480);
        }
        assert!(r.reserve().is_none());
        assert_eq!(r.dropped_packets, 1);
        assert!(r.reject(1, 480));
        let b = r.take_batch(8, 1 << 20);
        assert_eq!(b.iter().map(|x| x.1).collect::<Vec<_>>(), vec![100, 0, 100, 100]);
        r.release();
        assert!(r.is_empty());
    }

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
