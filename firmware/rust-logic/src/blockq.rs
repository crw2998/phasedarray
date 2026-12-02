//! Index logic of the single-producer / single-consumer block queue between
//! the capture reader (producer: one 128-frame DMA read per block) and the
//! processing thread (consumer: halfband, packetizer, Rice coding). The
//! firmware owns the block memory (internal RAM); this only hands out slot
//! numbers. Lock-free: the producer only writes `head`, the consumer only
//! writes `tail`, and indices run modulo `2 * capacity` so full and empty
//! are distinguishable without a separate counter.

use core::sync::atomic::{AtomicUsize, Ordering};

pub struct BlockIndex {
    cap: usize,
    head: AtomicUsize,
    tail: AtomicUsize,
}

impl BlockIndex {
    pub fn new(capacity: usize) -> Self {
        assert!(capacity >= 1);
        Self { cap: capacity, head: AtomicUsize::new(0), tail: AtomicUsize::new(0) }
    }

    pub fn capacity(&self) -> usize {
        self.cap
    }

    /// Blocks written and not yet consumed.
    pub fn len(&self) -> usize {
        let h = self.head.load(Ordering::Acquire);
        let t = self.tail.load(Ordering::Acquire);
        (h + 2 * self.cap - t) % (2 * self.cap)
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Producer: slot to fill next, or None when the queue is full. The slot
    /// stays the producer's until [`commit_write`](Self::commit_write).
    pub fn write_slot(&self) -> Option<usize> {
        let h = self.head.load(Ordering::Relaxed);
        let t = self.tail.load(Ordering::Acquire);
        if (h + 2 * self.cap - t) % (2 * self.cap) == self.cap {
            None
        } else {
            Some(h % self.cap)
        }
    }

    /// Producer: publish the slot returned by `write_slot`.
    pub fn commit_write(&self) {
        let h = self.head.load(Ordering::Relaxed);
        self.head.store((h + 1) % (2 * self.cap), Ordering::Release);
    }

    /// Consumer: oldest unconsumed slot, or None when empty.
    pub fn read_slot(&self) -> Option<usize> {
        let t = self.tail.load(Ordering::Relaxed);
        let h = self.head.load(Ordering::Acquire);
        if h == t {
            None
        } else {
            Some(t % self.cap)
        }
    }

    /// Consumer: hand the slot returned by `read_slot` back to the producer.
    pub fn commit_read(&self) {
        let t = self.tail.load(Ordering::Relaxed);
        self.tail.store((t + 1) % (2 * self.cap), Ordering::Release);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;

    #[test]
    fn fifo_full_empty_and_wrap() {
        let q = BlockIndex::new(3);
        assert!(q.read_slot().is_none());
        for round in 0..5 {
            for i in 0..3 {
                assert_eq!(q.write_slot(), Some((round * 3 + i) % 3));
                q.commit_write();
            }
            assert_eq!(q.len(), 3);
            assert!(q.write_slot().is_none(), "full");
            for i in 0..3 {
                assert_eq!(q.read_slot(), Some((round * 3 + i) % 3));
                q.commit_read();
            }
            assert!(q.is_empty());
        }
        // Interleaved partial fills across the 2*cap wrap.
        for k in 0..20usize {
            let s = q.write_slot().unwrap();
            q.commit_write();
            assert_eq!(q.read_slot(), Some(s));
            q.commit_read();
            assert_eq!(q.len(), 0, "k {k}");
        }
    }

    #[test]
    fn two_threads_keep_order() {
        let q = Arc::new(BlockIndex::new(8));
        let data: Arc<Vec<AtomicUsize>> = Arc::new((0..8).map(|_| AtomicUsize::new(0)).collect());
        let (qp, dp) = (q.clone(), data.clone());
        let n = 200_000usize;
        let prod = std::thread::spawn(move || {
            let mut full = 0;
            for v in 1..=n {
                loop {
                    if let Some(s) = qp.write_slot() {
                        dp[s].store(v, Ordering::Relaxed);
                        qp.commit_write();
                        break;
                    }
                    full += 1;
                    std::hint::spin_loop();
                }
            }
            full
        });
        let mut expect = 1;
        while expect <= n {
            if let Some(s) = q.read_slot() {
                assert_eq!(data[s].load(Ordering::Relaxed), expect);
                q.commit_read();
                expect += 1;
            }
        }
        prod.join().unwrap();
        assert!(q.is_empty());
    }
}
