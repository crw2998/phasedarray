//! Capability-aware SDK allocations with unique Rust ownership. The mutable
//! slice is only exposed through &mut self; shared blocks expose read-only data.
use anyhow::{ensure, Result};
use esp_idf_svc::sys;
use std::ops::{Deref, DerefMut};
use std::ptr::NonNull;

pub struct Buffer {
    pointer: NonNull<u8>,
    length: usize,
}

// Ownership moves with Buffer; there are no aliases outside its Rust slices.
// SDK heap allocations are not task-affine. Shared access is read-only.
unsafe impl Send for Buffer {}
unsafe impl Sync for Buffer {}

impl Buffer {
    pub fn psram(length: usize) -> Result<Self> {
        Self::new(length, sys::MALLOC_CAP_SPIRAM | sys::MALLOC_CAP_8BIT)
    }
    pub fn internal(length: usize) -> Result<Self> {
        Self::new(
            length,
            sys::MALLOC_CAP_INTERNAL | sys::MALLOC_CAP_DMA | sys::MALLOC_CAP_8BIT,
        )
    }
    fn new(length: usize, capabilities: u32) -> Result<Self> {
        ensure!(length != 0, "zero-sized audio allocation");
        // calloc ensures every byte belongs to an initialized u8 before safe
        // slices can reference it, including an incompletely filled last block.
        let pointer =
            NonNull::new(unsafe { sys::heap_caps_calloc(1, length, capabilities) }.cast())
                .ok_or_else(|| anyhow::anyhow!("audio allocation failed ({length} bytes)"))?;
        Ok(Self { pointer, length })
    }
}

impl Deref for Buffer {
    type Target = [u8];
    fn deref(&self) -> &[u8] {
        unsafe { std::slice::from_raw_parts(self.pointer.as_ptr(), self.length) }
    }
}
impl DerefMut for Buffer {
    fn deref_mut(&mut self) -> &mut [u8] {
        unsafe { std::slice::from_raw_parts_mut(self.pointer.as_ptr(), self.length) }
    }
}
impl Drop for Buffer {
    fn drop(&mut self) {
        unsafe { sys::heap_caps_free(self.pointer.as_ptr().cast()) };
    }
}
