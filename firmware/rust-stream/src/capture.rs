//! Capture on core 1, split in two threads so that nothing but DMA reads sits
//! between consecutive `native_pdm_read` calls.
//!
//! * **reader** (priority 20): drives the validated C component exactly as the
//!   bring-up app does (all eight slots, the configured DMA permutation, the
//!   USB-supply qualification gate) and reads 128-frame DMA blocks straight
//!   into slots of an internal-RAM block queue, with their esp_timer/SNTP
//!   stamps.
//! * **processor** (priority 15): halfband, packetizer, Rice coding, PSRAM
//!   ring. The packetizer encodes a completed packet one channel per step
//!   (one step after each block, more while the queue is empty), so no step
//!   does a whole packet's work. In 0.2.0 that was a 73 ms spike every 100 ms
//!   against a 74 ms queue. The per-channel working set is in internal RAM.
//!
//! The I2S DMA ring holds 85 ms (32 descriptors); the block queue (128 blocks
//! in PSRAM, 341 ms) absorbs processing bursts. The reader writes each 2 kB
//! block sequentially, which is cheap even in PSRAM. A DMA receive overflow
//! stops the C driver (by design); a full block queue stops capture the same
//! way. If streaming is still requested
//! the supply gate is re-checked and capture restarts as a new epoch (the
//! server sees FLAG_EPOCH_START and the overflow counter). Timing (longest
//! gap between DMA reads, longest processing step, queue depth) and the cause
//! of every stop go to STATUS and the "capture stopped" line.

use crate::power::{self, Adc};
use pacal_fw_logic::console::Supply;
use crate::ring::Ring;
use crate::{config::Config, Status};
use esp_idf_svc::hal::cpu::Core;
use esp_idf_svc::hal::task::thread::ThreadSpawnConfiguration;
use esp_idf_svc::sys::{self, esp_err_t, ESP_OK};
use pacal_fw_logic::blockq::BlockIndex;
use pacal_fw_logic::console::EncoderMode;
use pacal_fw_logic::packetizer::{encode_channels, PacketTiming, Packetizer, SharedFrames, SplitEncoder, Stamp};
use std::sync::{Condvar, Mutex};
use pacal_fw_logic::telemetry::Level;
use std::sync::atomic::Ordering;
use std::sync::{Arc, OnceLock};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

/// `NATIVE_PDM_ERR_DROPPED_FRAME` from native_pdm.h.
const NATIVE_PDM_ERR_DROPPED_FRAME: esp_err_t = 0x7101;
/// native_pdm_read returns at most 128 frames (one DMA descriptor), 2.67 ms.
const READ_FRAMES: usize = 128;
/// Block queue: 128 blocks = 341 ms at 48 kHz (265 kB of PSRAM).
const QUEUE_BLOCKS: usize = 128;
/// Without PSRAM: this many internal blocks.
const QUEUE_MIN: usize = 16;

/// Why capture stopped (STATUS `last_stop`, also on the "stopped" line).
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
#[repr(u32)]
pub enum StopCause {
    // 0 = "none" (no stop yet)
    Requested = 1,
    DmaOverflow = 2,
    DmaOverflowAtStart = 3,
    QueueFull = 4,
    ReadError = 5,
    StartError = 6,
    SupplyGate = 7,
}

impl StopCause {
    pub fn name(code: u32) -> &'static str {
        ["none", "stop", "dma_overflow", "dma_overflow_at_start", "queue_full", "read_error", "start_error", "supply_gate"]
            .get(code as usize)
            .copied()
            .unwrap_or("?")
    }
    fn describe(self) -> &'static str {
        match self {
            StopCause::Requested => "stop requested",
            StopCause::DmaOverflow => "DMA receive overflow: the reader fell more than 85 ms behind; restarting as a new epoch",
            StopCause::DmaOverflowAtStart => "DMA receive overflow during mic settling; restarting as a new epoch",
            StopCause::QueueFull => "block queue full: processing fell behind; restarting as a new epoch",
            StopCause::ReadError => "native_pdm_read error",
            StopCause::StartError => "native_pdm_start error",
            StopCause::SupplyGate => "USB supply (CC) outside the bench window",
        }
    }
}

const KIND_DATA: u8 = 0;
const KIND_EPOCH: u8 = 1;

/// One queue slot: a DMA read's worth of 8-slot frames, or an epoch marker.
#[repr(C)]
struct Block {
    kind: u8,
    after_overflow: bool,
    frames: u16,
    /// Epoch number (epoch markers).
    epoch: u32,
    timer_us: u64,
    /// SNTP wall clock, or i64::MIN when not synced.
    unix_us: i64,
    samples: [i16; READ_FRAMES * 8],
}

struct BlockQueue {
    blocks: Vec<*mut Block>,
    idx: BlockIndex,
    internal: usize,
    /// The processor's per-channel working space (Packetizer scratch).
    scratch: *mut i32,
    scratch_len: usize,
}

// Slot memory is touched only by the side the index hands it to.
unsafe impl Send for BlockQueue {}
unsafe impl Sync for BlockQueue {}

impl BlockQueue {
    fn alloc(decim: u8, pkt_ms: u32) -> Self {
        use sys::{heap_caps_get_free_size, heap_caps_malloc, MALLOC_CAP_8BIT, MALLOC_CAP_INTERNAL, MALLOC_CAP_SPIRAM};
        let free = unsafe { heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) };
        // The processor's working set first, in internal RAM (9.6 kB at 24 kHz).
        let scratch_len = Packetizer::frames_per_packet_for(decim, pkt_ms);
        let bytes = scratch_len * std::mem::size_of::<i32>();
        let mut scratch = unsafe { heap_caps_malloc(bytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) } as *mut i32;
        let scratch_internal = !scratch.is_null();
        if scratch.is_null() {
            scratch = unsafe { heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) } as *mut i32;
            assert!(!scratch.is_null(), "no memory for the packetizer scratch");
        }
        // The block queue in PSRAM (internal only if PSRAM is missing).
        let size = std::mem::size_of::<Block>();
        let mut blocks = Vec::with_capacity(QUEUE_BLOCKS);
        for _ in 0..QUEUE_BLOCKS {
            let p = unsafe { heap_caps_malloc(size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) } as *mut Block;
            if p.is_null() {
                break;
            }
            blocks.push(p);
        }
        let mut internal = 0;
        while blocks.len() < QUEUE_MIN {
            let p = unsafe { heap_caps_malloc(size, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) } as *mut Block;
            assert!(!p.is_null(), "no memory for the capture block queue");
            blocks.push(p);
            internal += 1;
        }
        let after = unsafe { heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) };
        println!(
            "PACAL capture queue {} blocks ({} ms; {} PSRAM, {} internal); packetizer scratch {} kB in {}; internal RAM free {} kB before, {} kB after (the DMA ring takes 68 kB at start)",
            blocks.len(),
            blocks.len() * READ_FRAMES * 1000 / 48_000,
            blocks.len() - internal,
            internal,
            bytes / 1024,
            if scratch_internal { "internal RAM" } else { "PSRAM (internal RAM full!)" },
            free / 1024,
            after / 1024
        );
        let idx = BlockIndex::new(blocks.len());
        Self { blocks, idx, internal, scratch, scratch_len }
    }
    /// # Safety: `i` must come from `idx.write_slot()` (producer) and not be committed yet.
    #[allow(clippy::mut_from_ref)]
    unsafe fn block_mut(&self, i: usize) -> &mut Block {
        let p: *mut Block = self.blocks[i];
        &mut *p
    }
    /// # Safety: `i` must come from `idx.read_slot()` (consumer) and not be committed yet.
    unsafe fn block(&self, i: usize) -> &Block {
        &*self.blocks[i]
    }
}

static QUEUE: OnceLock<BlockQueue> = OnceLock::new();

pub fn spawn(cfg: Config, boot_id: u32, ring: Arc<Ring>, status: Arc<Status>, adc: Adc) {
    ThreadSpawnConfiguration { name: Some(c"pacal-proc"), stack_size: 16 * 1024, priority: 15, pin_to_core: Some(Core::Core1), ..Default::default() }
        .set()
        .expect("thread config");
    let (c, s) = (cfg.clone(), status.clone());
    std::thread::Builder::new().stack_size(16 * 1024).spawn(move || processor(c, boot_id, ring, s)).expect("processing thread");
    ThreadSpawnConfiguration { name: Some(c"pacal-capture"), stack_size: 12 * 1024, priority: 20, pin_to_core: Some(Core::Core1), ..Default::default() }
        .set()
        .expect("thread config");
    std::thread::Builder::new().stack_size(12 * 1024).spawn(move || reader(cfg, status, adc)).expect("capture thread");
    ThreadSpawnConfiguration::default().set().expect("thread config");
}

fn err_name(e: esp_err_t) -> String {
    if e == NATIVE_PDM_ERR_DROPPED_FRAME {
        return "NATIVE_PDM_ERR_DROPPED_FRAME".into();
    }
    unsafe { std::ffi::CStr::from_ptr(sys::esp_err_to_name(e)) }.to_string_lossy().into_owned()
}

fn unix_us() -> i64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_micros() as i64).unwrap_or(0)
}

fn now_us() -> i64 {
    unsafe { sys::esp_timer_get_time() }
}

/// The queue and the processor's working space, allocated at the first
/// start once Wi-Fi has taken its internal RAM (or after 15 s).
fn queue(status: &Status, decim: u8, pkt_ms: u32) -> &'static BlockQueue {
    QUEUE.get_or_init(|| {
        let t0 = now_us();
        while !status.net_ready.load(Ordering::SeqCst) && now_us() - t0 < 15_000_000 {
            std::thread::sleep(Duration::from_millis(50));
        }
        let q = BlockQueue::alloc(decim, pkt_ms);
        status.queue_cap.store(q.blocks.len() as u32, Ordering::Relaxed);
        status.queue_internal.store(q.internal as u32, Ordering::Relaxed);
        q
    })
}

fn stopped(status: &Status, cause: StopCause) {
    status.last_stop.store(cause as u32, Ordering::Relaxed);
    match cause {
        StopCause::DmaOverflow | StopCause::DmaOverflowAtStart => {
            status.dma_overflows.fetch_add(1, Ordering::Relaxed);
        }
        StopCause::QueueFull => {
            status.queue_overflows.fetch_add(1, Ordering::Relaxed);
        }
        _ => {}
    }
}

fn reader(cfg: Config, status: Arc<Status>, adc: Adc) {
    let mut after_overflow = false;
    // Epoch numbers: 0 for the first start since boot, +1 for every start.
    let mut last_epoch: Option<u32> = None;
    let rate = 48_000 / cfg.decim.max(1) as u32;
    loop {
        if !status.run.load(Ordering::SeqCst) {
            after_overflow = false;
            std::thread::sleep(Duration::from_millis(50));
            continue;
        }
        let q = queue(&status, cfg.decim, cfg.pktms);
        // USB supply qualification: 64 calibrated CC samples in the bench
        // window, and /FAULT high (bringup/capture source_allows_capture).
        // The `supply` setting as of this start (`set supply` applies at the
        // next start); the in-capture re-check uses the same window.
        let supply = Supply::from_u8(status.supply_cfg.load(Ordering::SeqCst) as u8);
        status.supply_active.store(supply.to_u8() as u32, Ordering::SeqCst);
        let (cc_min, cc_max) = supply.cc_window_mv();
        // Strict: all 64 samples (mics off) in the window.
        let cc = adc.cc_stats_mv(64);
        crate::telemetry::record_cc(&status, crate::telemetry::CC_GATE, &cc);
        let qualified = match cc {
            Ok(st) => {
                println!(
                    "PACAL CC calibrated range {}..{} mV (median {}); gate {cc_min}..{cc_max} mV, all samples (supply {})",
                    st.min_mv,
                    st.max_mv,
                    st.med_mv,
                    supply.name()
                );
                st.all_in((cc_min, cc_max))
            }
            Err(e) => {
                log_error!("{e}");
                false
            }
        };
        if !qualified || !power::fault_ok() {
            log_error!("CC_gate_or_power_fault: capture refused, mic power stays off");
            stopped(&status, StopCause::SupplyGate);
            status.run.store(false, Ordering::SeqCst);
            continue;
        }
        if !cfg.portmap.iter().enumerate().all(|(i, _)| cfg.portmap.contains(&(i as u8))) {
            log_error!("portmap is not a permutation");
            status.run.store(false, Ordering::SeqCst);
            continue;
        }
        // The processor owns the packetizer: let it finish the previous epoch
        // so the epoch marker below is the only block in the queue.
        let t0 = now_us();
        while !q.idx.is_empty() && now_us() - t0 < 2_000_000 {
            std::thread::sleep(Duration::from_millis(5));
        }
        // A stop during the gate or the drain: don't power the mics.
        if !status.run.load(Ordering::SeqCst) {
            continue;
        }
        let e = unsafe { sys::pdm::native_pdm_start(0xff, cfg.portmap.as_ptr(), qualified) };
        if e == NATIVE_PDM_ERR_DROPPED_FRAME {
            stopped(&status, StopCause::DmaOverflowAtStart);
            crate::telemetry::event(Level::Warn, true, format!("capture stopped (cause=dma_overflow_at_start: {}); mic power and clocks off", StopCause::DmaOverflowAtStart.describe()));
            after_overflow = true;
            std::thread::sleep(Duration::from_millis(100));
            continue;
        }
        if e != ESP_OK {
            stopped(&status, StopCause::StartError);
            log_error!("native_pdm_start {}; power and clocks off", err_name(e));
            status.run.store(false, Ordering::SeqCst);
            std::thread::sleep(Duration::from_secs(1));
            continue;
        }
        let Some(i) = q.idx.write_slot() else {
            unsafe { sys::pdm::native_pdm_stop() };
            stopped(&status, StopCause::QueueFull);
            crate::telemetry::event(Level::Warn, true, "capture stopped (cause=queue_full before the first read: processing is stuck); mic power and clocks off".into());
            after_overflow = true;
            continue;
        };
        let epoch = last_epoch.map_or(0, |e| e + 1);
        last_epoch = Some(epoch);
        {
            let b = unsafe { q.block_mut(i) };
            b.kind = KIND_EPOCH;
            b.after_overflow = after_overflow;
            b.frames = 0;
            b.epoch = epoch;
        }
        q.idx.commit_write();
        let restart = after_overflow;
        after_overflow = false;
        status.epoch.store(epoch, Ordering::Relaxed);
        status.capturing.store(true, Ordering::SeqCst);
        log_info!("capture started: epoch {epoch} at {rate} Hz");
        if supply == Supply::UsbDefault && !restart {
            log_info!("NOTE supply mode usb-default: accepting default-USB sources (CC sense >= 150 mV); host must supply ~500 mA");
        }

        // Per-epoch timing for the "stopped" line; STATUS keeps windowed maxima.
        let started = now_us();
        let mut last_return = started;
        let (mut gap_max, mut depth_max, mut blocks) = (0u32, 0usize, 0u32);
        let mut read_err = ESP_OK;
        let cause = loop {
            if !status.run.load(Ordering::Relaxed) {
                break StopCause::Requested;
            }
            let Some(i) = q.idx.write_slot() else { break StopCause::QueueFull };
            let b = unsafe { q.block_mut(i) };
            let mut frames: usize = 0;
            let e = unsafe { sys::pdm::native_pdm_read(b.samples.as_mut_ptr(), b.samples.len(), &mut frames) };
            let now = now_us();
            let gap = (now - last_return).clamp(0, u32::MAX as i64) as u32;
            last_return = now;
            gap_max = gap_max.max(gap);
            status.read_gap_max_us.fetch_max(gap, Ordering::Relaxed);
            if e == NATIVE_PDM_ERR_DROPPED_FRAME {
                break StopCause::DmaOverflow;
            }
            if frames == 0 {
                if e != ESP_OK {
                    read_err = e;
                    break StopCause::ReadError;
                }
                continue;
            }
            b.kind = KIND_DATA;
            b.frames = frames as u16;
            b.timer_us = now as u64;
            b.unix_us = if status.sntp_synced.load(Ordering::Relaxed) { unix_us() } else { i64::MIN };
            q.idx.commit_write();
            blocks += 1;
            let depth = q.idx.len();
            depth_max = depth_max.max(depth);
            status.queue_max.fetch_max(depth as u32, Ordering::Relaxed);
        };
        let stop = unsafe { sys::pdm::native_pdm_stop() };
        status.capturing.store(false, Ordering::SeqCst);
        let cause = if cause == StopCause::Requested && stop == NATIVE_PDM_ERR_DROPPED_FRAME { StopCause::DmaOverflow } else { cause };
        let cause = if status.cc_stop.swap(false, Ordering::SeqCst) && cause == StopCause::Requested { StopCause::SupplyGate } else { cause };
        stopped(&status, cause);
        let detail = if cause == StopCause::ReadError { format!(" {}", err_name(read_err)) } else { String::new() };
        let level = match cause {
            StopCause::Requested => Level::Info,
            StopCause::DmaOverflow | StopCause::DmaOverflowAtStart | StopCause::QueueFull => Level::Warn,
            _ => Level::Error,
        };
        crate::telemetry::event(
            level,
            true,
            format!(
            "capture stopped (cause={}{detail}: {}) epoch {epoch} after {:.1} s, {} blocks; this epoch: read_gap_max_us={} queue_max={}/{}; mic power and clocks off",
            StopCause::name(cause as u32),
            cause.describe(),
            (now_us() - started) as f64 / 1e6,
            blocks,
            gap_max,
            depth_max,
            q.idx.capacity()
            ),
        );
        match cause {
            StopCause::DmaOverflow | StopCause::QueueFull => after_overflow = true,
            StopCause::ReadError => status.run.store(false, Ordering::SeqCst),
            _ => {}
        }
    }
}

/// Core-0 split helper (`encoder dual`): encodes channels 4..7 of each
/// packet while the processor encodes 0..3 on core 1. Started on first use.
struct CoreHelper {
    st: Mutex<HelperState>,
    cv: Condvar,
}

#[derive(Default)]
struct HelperState {
    job: Option<(SharedFrames, usize)>,
    result: Option<(Vec<u8>, bool, (u32, u32))>,
}

impl SplitEncoder for CoreHelper {
    fn start(&self, frames: SharedFrames, first: usize) {
        if let Ok(mut g) = self.st.lock() {
            g.job = Some((frames, first));
            g.result = None;
        }
        self.cv.notify_all();
    }
    fn finish(&self, bytes: &mut Vec<u8>) -> (bool, (u32, u32)) {
        let mut g = self.st.lock().unwrap();
        loop {
            if let Some((b, clipped, pending)) = g.result.take() {
                bytes.extend_from_slice(&b);
                return (clipped, pending);
            }
            g = self.cv.wait(g).unwrap();
        }
    }
}

static HELPER: OnceLock<&'static CoreHelper> = OnceLock::new();

fn helper(status: &Arc<Status>, decim: u8, pkt_ms: u32) -> Option<&'static CoreHelper> {
    if let Some(h) = HELPER.get() {
        return Some(h);
    }
    let fpp = Packetizer::frames_per_packet_for(decim, pkt_ms);
    let p = unsafe { sys::heap_caps_malloc(fpp * 4, sys::MALLOC_CAP_INTERNAL | sys::MALLOC_CAP_8BIT) } as *mut i32;
    if p.is_null() {
        log_warn!("encoder dual: no internal RAM for the helper; staying on one core");
        return None;
    }
    let scratch: &'static mut [i32] = unsafe { std::slice::from_raw_parts_mut(p, fpp) };
    let h: &'static CoreHelper = Box::leak(Box::new(CoreHelper { st: Mutex::new(HelperState::default()), cv: Condvar::new() }));
    let st = status.clone();
    ThreadSpawnConfiguration { name: Some(c"pacal-enc0"), stack_size: 8 * 1024, priority: 11, pin_to_core: Some(Core::Core0), ..Default::default() }
        .set()
        .ok()?;
    let spawned = std::thread::Builder::new().stack_size(8 * 1024).spawn(move || {
        let mut out: Vec<u8> = Vec::with_capacity(fpp * 8 + 64);
        loop {
            let (frames, first) = {
                let mut g = h.st.lock().unwrap();
                loop {
                    if let Some(j) = g.job.take() {
                        break j;
                    }
                    g = h.cv.wait(g).unwrap();
                }
            };
            let t0 = now_us();
            out.clear();
            let (clipped, pending) = encode_channels(unsafe { frames.as_slice() }, first, scratch, &mut out);
            st.helper_busy_us.fetch_add((now_us() - t0).clamp(0, u32::MAX as i64) as u32, Ordering::Relaxed);
            if let Ok(mut g) = h.st.lock() {
                g.result = Some((std::mem::take(&mut out), clipped, pending));
            }
            out = Vec::with_capacity(fpp * 8 + 64);
            h.cv.notify_all();
        }
    });
    let _ = ThreadSpawnConfiguration::default().set();
    if spawned.is_err() {
        log_warn!("encoder dual: helper thread failed; staying on one core");
        return None;
    }
    log_info!("encoder dual: channels 4-7 encoded on core 0");
    let _ = HELPER.set(h);
    HELPER.get().copied()
}

fn clock_us() -> u64 {
    now_us() as u64
}

fn record_packet_timing(s: &Status, t: &PacketTiming) {
    let r = Ordering::Relaxed;
    s.pkt_n.fetch_add(1, r);
    s.pkt_decim_sum.fetch_add(t.decim_us, r);
    s.pkt_decim_max.fetch_max(t.decim_us, r);
    s.pkt_enc_sum.fetch_add(t.encode_us, r);
    s.pkt_enc_max.fetch_max(t.encode_us, r);
    s.pkt_enc_step_max.fetch_max(t.encode_step_max_us, r);
    s.pkt_fin_sum.fetch_add(t.finish_us, r);
    s.pkt_fin_max.fetch_max(t.finish_us, r);
    s.pkt_ring_sum.fetch_add(t.ring_us, r);
    s.pkt_ring_max.fetch_max(t.ring_us, r);
}

fn processor(cfg: Config, boot_id: u32, ring: Arc<Ring>, status: Arc<Status>) {
    let q = loop {
        if let Some(q) = QUEUE.get() {
            break q;
        }
        std::thread::sleep(Duration::from_millis(50));
    };
    // Only this thread ever uses the scratch (allocated once, never freed).
    let scratch: &'static mut [i32] = unsafe { std::slice::from_raw_parts_mut(q.scratch, q.scratch_len) };
    let mut pk = Packetizer::with_scratch(boot_id, cfg.decim, cfg.pktms, scratch);
    pk.set_clock(clock_us);
    let mut emit = |bytes: &[u8]| {
        let ok = ring.push(bytes);
        if ok {
            status.packets_queued.fetch_add(1, Ordering::Relaxed);
        }
        ok
    };
    let mut seen = 0u32;
    // Test hook (console `test noise <peak>`): uniform noise instead of the
    // mic audio, generated here and timed separately (`test_gen_us`).
    let mut noise = [0i16; READ_FRAMES * 8];
    let mut rng: u32 = 0x9e37_79b9;
    loop {
        let mode = EncoderMode::from_u8(status.encoder_mode.load(Ordering::Relaxed) as u8);
        pk.reference_encoder = mode == EncoderMode::Reference;
        pk.split = if mode == EncoderMode::Dual { helper(&status, cfg.decim, cfg.pktms).map(|h| h as &'static dyn SplitEncoder) } else { None };
        let mut t0 = now_us();
        if let Some(i) = q.idx.read_slot() {
            let b = unsafe { q.block(i) };
            if b.kind == KIND_EPOCH {
                pk.start_epoch(b.epoch, b.after_overflow);
            } else {
                let stamp = Stamp { timer_us: b.timer_us, unix_us: (b.unix_us != i64::MIN).then_some(b.unix_us) };
                let n = b.frames as usize * 8;
                let peak = status.test_noise_peak.load(Ordering::Relaxed);
                if peak > 0 {
                    let span = 2 * peak + 1;
                    for v in noise[..n].iter_mut() {
                        rng ^= rng << 13;
                        rng ^= rng >> 17;
                        rng ^= rng << 5;
                        *v = ((((rng >> 16) * span) >> 16) as i32 - peak as i32) as i16;
                    }
                    let t1 = now_us();
                    status.test_gen_us.fetch_add((t1 - t0).clamp(0, u32::MAX as i64) as u32, Ordering::Relaxed);
                    t0 = t1;
                    pk.feed(&noise[..n], stamp, &mut emit);
                } else {
                    // Decimate the block, then at most one encoding step.
                    pk.feed(&b.samples[..n], stamp, &mut emit);
                }
            }
            q.idx.commit_read();
        } else if pk.busy() {
            // Queue empty: one more encoding step (a channel, or CRC + ring).
            pk.step(&mut emit);
        } else {
            std::thread::sleep(Duration::from_millis(2));
            continue;
        }
        let dt = (now_us() - t0).clamp(0, u32::MAX as i64) as u32;
        status.proc_max_us.fetch_max(dt, Ordering::Relaxed);
        status.proc_busy_us.fetch_add(dt, Ordering::Relaxed);
        status.dropped_frames.store(pk.dropped_frames, Ordering::Relaxed);
        if pk.packets_emitted != seen {
            seen = pk.packets_emitted;
            record_packet_timing(&status, &pk.timing);
        }
    }
}
