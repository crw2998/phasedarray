//! Ownership pool for preallocated audio buffers shared by independent consumers.
//!
//! A producer exclusively owns each acquired buffer. Publishing consumes that
//! exclusive lease and produces an immutable Arc. The last consumer to drop its
//! Arc returns the buffer to the pool; no buffer can be refilled while borrowed.
use std::ops::{Deref, DerefMut};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc::{self, Receiver, SyncSender, TryRecvError};
use std::sync::Arc;

pub struct Pool<B> {
    available: Receiver<B>,
    shared: Arc<PoolState<B>>,
    capacity: usize,
}

struct PoolState<B> {
    returned: SyncSender<B>,
    outstanding: AtomicUsize,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PoolEmpty;

pub struct OwnedBlock<B> {
    buffer: Option<B>,
    shared: Arc<PoolState<B>>,
}

pub struct FrameBlock<B> {
    buffer: Option<B>,
    length: usize,
    shared: Arc<PoolState<B>>,
}

impl<B> Pool<B> {
    /// Buffers must already be allocated. A pool cannot grow during capture.
    pub fn from_buffers(buffers: Vec<B>) -> Self {
        assert!(!buffers.is_empty(), "audio pool cannot be empty");
        let capacity = buffers.len();
        let (returned, available) = mpsc::sync_channel(capacity);
        for buffer in buffers {
            // Capacity equals the number of initial buffers; this cannot block.
            assert!(returned.try_send(buffer).is_ok());
        }
        Self {
            available,
            shared: Arc::new(PoolState {
                returned,
                outstanding: AtomicUsize::new(0),
            }),
            capacity,
        }
    }

    /// Nonblocking: empty means the producer must report an overrun, not wait
    /// for output while hardware DMA keeps receiving.
    pub fn try_acquire(&self) -> Result<OwnedBlock<B>, PoolEmpty> {
        match self.available.try_recv() {
            Ok(buffer) => {
                self.shared.outstanding.fetch_add(1, Ordering::AcqRel);
                Ok(OwnedBlock {
                    buffer: Some(buffer),
                    shared: self.shared.clone(),
                })
            }
            Err(TryRecvError::Empty | TryRecvError::Disconnected) => Err(PoolEmpty),
        }
    }

    pub fn capacity(&self) -> usize {
        self.capacity
    }

    /// Buffers held by producer or any consumers, not the sum of Arc references.
    pub fn outstanding(&self) -> usize {
        self.shared.outstanding.load(Ordering::Acquire)
    }

    pub fn available(&self) -> usize {
        self.capacity - self.outstanding()
    }
}

impl<B> OwnedBlock<B> {
    /// The caller chooses the valid byte count within its buffer type. Publishing
    /// removes mutable access; all consumers receive the same immutable payload.
    pub fn publish(mut self, length: usize) -> Arc<FrameBlock<B>> {
        Arc::new(FrameBlock {
            buffer: self.buffer.take(),
            length,
            shared: self.shared.clone(),
        })
    }
}

impl<B> Deref for OwnedBlock<B> {
    type Target = B;
    fn deref(&self) -> &B {
        self.buffer.as_ref().expect("unpublished buffer")
    }
}

impl<B> DerefMut for OwnedBlock<B> {
    fn deref_mut(&mut self) -> &mut B {
        self.buffer.as_mut().expect("unpublished buffer")
    }
}

impl<B> FrameBlock<B> {
    pub fn buffer(&self) -> &B {
        self.buffer.as_ref().expect("published buffer")
    }
    pub fn len(&self) -> usize {
        self.length
    }
    pub fn is_empty(&self) -> bool {
        self.length == 0
    }
}

impl<B> PoolState<B> {
    fn return_buffer(&self, buffer: B) {
        // Decrement before making the buffer available so a new acquisition
        // cannot transiently count the same buffer twice.
        self.outstanding.fetch_sub(1, Ordering::AcqRel);
        // The return channel has room for every allocated buffer. Disconnected
        // means the producer/pool was destroyed; the returned buffer then drops.
        let _ = self.returned.try_send(buffer);
    }
}

impl<B> Drop for OwnedBlock<B> {
    fn drop(&mut self) {
        if let Some(buffer) = self.buffer.take() {
            self.shared.return_buffer(buffer);
        }
    }
}

impl<B> Drop for FrameBlock<B> {
    fn drop(&mut self) {
        if let Some(buffer) = self.buffer.take() {
            self.shared.return_buffer(buffer);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::{Barrier, Mutex};
    use std::thread;

    #[test]
    fn last_consumer_returns_buffer_and_unpublished_lease_also_returns() {
        let pool = Pool::from_buffers(vec![vec![0u8; 16]]);
        let mut owned = pool.try_acquire().unwrap();
        owned[0] = 7;
        assert_eq!(pool.outstanding(), 1);
        let first = owned.publish(16);
        let second = first.clone();
        drop(first);
        assert!(pool.try_acquire().is_err());
        assert_eq!(second.buffer()[0], 7);
        drop(second);
        assert_eq!(pool.available(), 1);
        let returned = pool.try_acquire().unwrap();
        assert_eq!(returned[0], 7);
        drop(returned);
        assert_eq!(pool.outstanding(), 0);
    }

    #[test]
    fn simultaneous_last_reference_releases_never_lose_a_pool_buffer() {
        let pool = Pool::from_buffers((0..64).map(|_| vec![0u8; 16]).collect());
        let barrier = Arc::new(Barrier::new(3));
        let blocks: Vec<_> = (0..64)
            .map(|_| pool.try_acquire().unwrap().publish(16))
            .collect();
        let other = blocks.clone();
        let one = barrier.clone();
        let first = thread::spawn(move || {
            one.wait();
            drop(blocks);
        });
        let two = barrier.clone();
        let second = thread::spawn(move || {
            two.wait();
            drop(other);
        });
        barrier.wait();
        first.join().unwrap();
        second.join().unwrap();
        assert_eq!(pool.outstanding(), 0);
        let acquired: Vec<_> = (0..64).map(|_| pool.try_acquire().unwrap()).collect();
        assert!(pool.try_acquire().is_err());
        drop(acquired);
        assert_eq!(pool.available(), 64);
    }

    #[test]
    fn two_real_consumers_preserve_content_through_exhaustion_and_reuse() {
        let pool = Pool::from_buffers((0..8).map(|_| vec![0u8; 128]).collect());
        let (sd_tx, sd_rx) = mpsc::sync_channel::<Arc<FrameBlock<Vec<u8>>>>(8);
        let (net_tx, net_rx) = mpsc::sync_channel::<Arc<FrameBlock<Vec<u8>>>>(8);
        let counts = Arc::new(Mutex::new([0usize; 2]));
        let consumers: Vec<_> = [sd_rx, net_rx]
            .into_iter()
            .enumerate()
            .map(|(index, rx)| {
                let counts = counts.clone();
                thread::spawn(move || {
                    let mut expected = 0usize;
                    while let Ok(frame) = rx.recv() {
                        assert_eq!(frame.len(), 128);
                        assert!(frame
                            .buffer()
                            .iter()
                            .all(|&byte| byte == (expected % 251) as u8));
                        if expected % (index + 2) == 0 {
                            thread::yield_now();
                        }
                        expected += 1;
                    }
                    counts.lock().unwrap()[index] = expected;
                })
            })
            .collect();
        for sequence in 0..2400 {
            let mut buffer = loop {
                if let Ok(buffer) = pool.try_acquire() {
                    break buffer;
                }
                thread::yield_now();
            };
            buffer.fill((sequence % 251) as u8);
            let frame = buffer.publish(128);
            sd_tx.send(frame.clone()).unwrap();
            net_tx.send(frame).unwrap();
        }
        drop(sd_tx);
        drop(net_tx);
        for consumer in consumers {
            consumer.join().unwrap();
        }
        assert_eq!(*counts.lock().unwrap(), [2400, 2400]);
        assert_eq!(pool.outstanding(), 0);
        assert_eq!(pool.available(), pool.capacity());
    }

    #[test]
    fn a_failed_consumer_drops_its_backlog_without_invalidating_other_views() {
        let pool = Pool::from_buffers(vec![vec![42u8; 32]]);
        let frame = pool.try_acquire().unwrap().publish(17);
        let surviving = frame.clone();
        let (tx, rx) = mpsc::sync_channel(1);
        tx.send(frame).unwrap();
        drop(rx);
        assert_eq!(surviving.len(), 17);
        assert!(surviving.buffer().iter().all(|&v| v == 42));
        assert!(pool.try_acquire().is_err());
        drop(surviving);
        assert!(pool.try_acquire().is_ok());
    }
}
