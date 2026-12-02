//! PSRAM slot ring between capture (producer) and uplink (consumer). Index
//! logic is `pacal_fw_logic::ring::RingState` (host-tested); this file owns
//! the raw slot memory.
//!
//! Slots are sized for one worst-case (raw) packet of the configured length:
//! 64-byte header + frames x 8 channels x 2 bytes (20 ms at 24 kHz: 7.7 kB).
//! The ring takes 4 MB of PSRAM, i.e. ~10 s of audio at any packet length
//! (20 ms: 541 slots; 100 ms: 108).

use pacal_fw_logic::ring::{RingState, SlotMeta};
use pacal_proto::packet::{PacketHeader, HEADER_LEN};
use std::sync::Mutex;

/// PSRAM budget for the ring.
pub const RING_BYTES: usize = 4 * 1024 * 1024;
const INTERNAL_SLOTS: usize = 4;

pub struct Ring {
    mem: *mut u8,
    psram: bool,
    slot_bytes: usize,
    state: Mutex<RingState>,
}

// The raw slot memory is only written for slots the state hands to the
// writer and only read for slots handed to the reader; the sets are disjoint.
unsafe impl Send for Ring {}
unsafe impl Sync for Ring {}

impl Ring {
    /// `frames_per_packet`: at the stream rate (e.g. 480 for 20 ms at 24 kHz).
    pub fn new(frames_per_packet: usize) -> Self {
        use esp_idf_svc::sys::{heap_caps_malloc, MALLOC_CAP_8BIT, MALLOC_CAP_SPIRAM};
        let slot_bytes = (HEADER_LEN + frames_per_packet * 8 * 2).next_multiple_of(64);
        let mut n = (RING_BYTES / slot_bytes).clamp(2, 2000);
        let mut mem = unsafe { heap_caps_malloc(n * slot_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) as *mut u8 };
        let mut psram = true;
        if mem.is_null() {
            n = INTERNAL_SLOTS;
            psram = false;
            mem = unsafe { esp_idf_svc::sys::malloc((n * slot_bytes) as _) as *mut u8 };
            assert!(!mem.is_null(), "no memory for the upload ring");
        }
        Self { mem, psram, slot_bytes, state: Mutex::new(RingState::new(n)) }
    }
    pub fn in_psram(&self) -> bool {
        self.psram
    }
    pub fn slot_bytes(&self) -> usize {
        self.slot_bytes
    }
    pub fn nslots(&self) -> usize {
        self.state.lock().unwrap().nslots
    }
    pub fn len(&self) -> usize {
        self.state.lock().unwrap().len()
    }

    /// Store one packet; false if the ring is full or the packet too big.
    /// Its header gives the identity used by WebSocket acks.
    pub fn push(&self, bytes: &[u8]) -> bool {
        if bytes.len() > self.slot_bytes {
            return false;
        }
        let meta = match PacketHeader::parse(bytes) {
            Ok(h) => SlotMeta {
                epoch: h.epoch,
                first_frame: h.first_frame,
                end_frame: h.first_frame + h.frames as u64,
                born_ms: crate::now_ms(),
                dropped: false,
            },
            Err(_) => return false,
        };
        let mut st = self.state.lock().unwrap();
        let Some(slot) = st.reserve() else { return false };
        unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), self.mem.add(slot * self.slot_bytes), bytes.len()) };
        st.commit_meta(slot, bytes.len() as u32, meta);
        true
    }

    /// Bytes of a slot handed out by `take_batch` or `next_unsent` (not
    /// freed while the uplink thread, the only one that frees, reads it).
    pub fn slot(&self, slot: usize, len: u32) -> &[u8] {
        unsafe { std::slice::from_raw_parts(self.mem.add(slot * self.slot_bytes), len as usize) }
    }

    // HTTPS POST (fallback)
    pub fn take_batch(&self, max_slots: usize, max_bytes: usize) -> Vec<(usize, u32)> {
        self.state.lock().unwrap().take_batch(max_slots, max_bytes)
    }
    pub fn release(&self) {
        self.state.lock().unwrap().release();
    }
    pub fn abort(&self) {
        self.state.lock().unwrap().abort();
    }

    // WebSocket
    pub fn next_unsent(&self) -> Option<(usize, u32)> {
        self.state.lock().unwrap().next_unsent()
    }
    pub fn mark_sent(&self) {
        self.state.lock().unwrap().mark_sent();
    }
    pub fn rewind(&self) {
        self.state.lock().unwrap().rewind();
    }
    pub fn ack(&self, epoch: u32, end_frame: u64) -> usize {
        self.state.lock().unwrap().ack(epoch, end_frame)
    }
    pub fn reject(&self, epoch: u32, first_frame: u64) -> bool {
        self.state.lock().unwrap().reject(epoch, first_frame)
    }
    /// Age of the oldest queued (unacked) packet, ms.
    pub fn age_ms(&self) -> u64 {
        self.state.lock().unwrap().oldest_born_ms().map_or(0, |b| crate::now_ms().saturating_sub(b))
    }
}
