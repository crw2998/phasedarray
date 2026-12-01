//! PSRAM slot ring between capture (producer) and uplink (consumer). Index
//! logic is `pacal_fw_logic::ring::RingState` (host-tested); this file owns
//! the raw slot memory.

use pacal_fw_logic::ring::RingState;
use std::sync::Mutex;

/// One packet: header + worst-case raw 100 ms at 48 kHz would be 76.8 kB, so
/// at 48 kHz packets are stored only if they compress (or the ring drops them);
/// at 24 kHz raw is 38.4 kB.
pub const SLOT_BYTES: usize = 40 * 1024;
/// 100 slots x 100 ms = 10 s of buffering (4 MB of the 8 MB PSRAM).
pub const PSRAM_SLOTS: usize = 100;
const INTERNAL_SLOTS: usize = 4;

pub struct Ring {
    mem: *mut u8,
    psram: bool,
    state: Mutex<RingState>,
}

// The raw slot memory is only written for slots the state hands to the
// writer and only read for slots handed to the reader; the sets are disjoint.
unsafe impl Send for Ring {}
unsafe impl Sync for Ring {}

impl Ring {
    pub fn new() -> Self {
        use esp_idf_svc::sys::{heap_caps_malloc, MALLOC_CAP_8BIT, MALLOC_CAP_SPIRAM};
        let mut n = PSRAM_SLOTS;
        let mut mem = unsafe { heap_caps_malloc(n * SLOT_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) as *mut u8 };
        let mut psram = true;
        if mem.is_null() {
            n = INTERNAL_SLOTS;
            psram = false;
            mem = unsafe { esp_idf_svc::sys::malloc((n * SLOT_BYTES) as _) as *mut u8 };
            assert!(!mem.is_null(), "no memory for the upload ring");
        }
        Self { mem, psram, state: Mutex::new(RingState::new(n)) }
    }
    pub fn in_psram(&self) -> bool {
        self.psram
    }
    pub fn nslots(&self) -> usize {
        self.state.lock().unwrap().nslots
    }
    pub fn len(&self) -> usize {
        self.state.lock().unwrap().len()
    }

    /// Store one packet; false if the ring is full or the packet too big.
    pub fn push(&self, bytes: &[u8]) -> bool {
        if bytes.len() > SLOT_BYTES {
            return false;
        }
        let mut st = self.state.lock().unwrap();
        let Some(slot) = st.reserve() else { return false };
        unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), self.mem.add(slot * SLOT_BYTES), bytes.len()) };
        st.commit(slot, bytes.len() as u32);
        true
    }

    /// Take a batch for sending: (slot, len) pairs.
    pub fn take_batch(&self, max_slots: usize, max_bytes: usize) -> Vec<(usize, u32)> {
        self.state.lock().unwrap().take_batch(max_slots, max_bytes)
    }

    /// Bytes of a slot in the current in-flight batch.
    pub fn slot(&self, slot: usize, len: u32) -> &[u8] {
        unsafe { std::slice::from_raw_parts(self.mem.add(slot * SLOT_BYTES), len as usize) }
    }

    pub fn release(&self) {
        self.state.lock().unwrap().release();
    }
    pub fn abort(&self) {
        self.state.lock().unwrap().abort();
    }
}
